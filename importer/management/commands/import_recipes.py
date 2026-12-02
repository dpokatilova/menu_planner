import logging
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError

from ai.client import AIError, ai_is_configured
from importer.fetchers import FetchError, iter_meals
from importer.schemas import InvalidRecipeData
from importer.services import UnitMismatch, enrich_with_ai, save_recipe
from leftovers.names import load_product_index
from recipes.models import DietTag, Recipe

logger = logging.getLogger(__name__)

MAX_CONSECUTIVE_AI_ERRORS = 3


class Command(BaseCommand):
    help = "Імпортує рецепти з публічного API, обробляє їх через AI і зберігає як pending."

    def add_arguments(self, parser):
        parser.add_argument("--source", default="themealdb", choices=["themealdb"])
        parser.add_argument("--limit", type=int, default=20, help="Скільки нових рецептів обробити")
        parser.add_argument("--dry-run", action="store_true", help="Нічого не зберігати")
        parser.add_argument(
            "--delay",
            type=float,
            default=0,
            help="Пауза в секундах між викликами AI (щоб не перевищувати ліміт запитів)",
        )

    def handle(self, *args, **options):
        limit = options["limit"]
        dry_run = options["dry_run"]
        delay = options["delay"]
        if limit < 1:
            raise CommandError("--limit має бути не менше 1")
        if delay < 0:
            raise CommandError("--delay не може бути від'ємним")
        if not ai_is_configured():
            raise CommandError("Не налаштовано AI: додайте GEMINI_API_KEY або GROQ_API_KEY у .env")

        known_ids = set(
            Recipe.objects.filter(source=Recipe.Source.IMPORTED).values_list("external_id", flat=True)
        )
        diet_tag_slugs = list(DietTag.objects.values_list("slug", flat=True))
        index = load_product_index()
        counts = {"imported": 0, "skipped": 0, "errors": 0}
        ai_failures = 0
        problem = None

        try:
            processed = 0
            for meal in iter_meals():
                if meal["external_id"] in known_ids:
                    counts["skipped"] += 1
                    continue
                if processed > 0 and delay > 0:
                    time.sleep(delay)
                processed += 1
                try:
                    data = enrich_with_ai(meal, diet_tag_slugs, index.values())
                    result = save_recipe(meal, data, index, dry_run=dry_run)
                except AIError as exc:
                    ai_failures += 1
                    self.report_error(meal, f"AI: {exc}", counts)
                    if ai_failures >= MAX_CONSECUTIVE_AI_ERRORS:
                        problem = "AI недоступний кілька разів поспіль, імпорт зупинено"
                        break
                except InvalidRecipeData as exc:
                    ai_failures = 0
                    self.report_error(meal, f"відповідь AI не пройшла перевірку: {exc.summary}", counts)
                except UnitMismatch as exc:
                    ai_failures = 0
                    self.report_error(meal, f"одиниці: {exc}", counts)
                except IntegrityError:
                    ai_failures = 0
                    counts["skipped"] += 1
                else:
                    ai_failures = 0
                    counts["imported"] += 1
                    known_ids.add(meal["external_id"])
                    if not dry_run:
                        index.update(result.new_products)
                    self.report_success(result, dry_run)
                if processed >= limit:
                    break
        except FetchError as exc:
            problem = f"Не вдалося завантажити рецепти: {exc}"

        prefix = "[dry-run, нічого не збережено] " if dry_run else ""
        self.stdout.write(
            f"{prefix}Імпортовано: {counts['imported']}, пропущено (вже є): {counts['skipped']}, "
            f"помилок: {counts['errors']}"
        )
        if problem:
            raise CommandError(problem)

    def report_success(self, result, dry_run):
        tags = ", ".join(result.tags) or "немає"
        line = (
            f"{result.title}: {result.ingredient_count} інгредієнтів, {result.calories} ккал, "
            f"теги: {tags}, нових продуктів: {len(result.new_products)}"
        )
        self.stdout.write(("[dry-run] " if dry_run else "+ ") + line)

    def report_error(self, meal, reason, counts):
        counts["errors"] += 1
        message = f"! {meal['external_id']} {meal['title']}: {reason}"[:400]
        logger.warning(message)
        self.stderr.write(message)