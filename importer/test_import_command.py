from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from ai.client import AIError
from importer.fetchers import FetchError
from importer.test_schemas import ai_recipe
from recipes.models import Product, Recipe

import importer.management.commands.import_recipes 

MODULE = "importer.management.commands.import_recipes"


def meal(number):
    return {
        "external_id": str(number),
        "title": f"Meal {number}",
        "category": "Beef",
        "area": "Italian",
        "instructions": "Cook.",
        "image_url": "https://example.com/a.jpg",
        "ingredients": [{"name": "Beetroot", "measure": "300g"}],
    }


class ImportRecipesCommandTests(TestCase):
    def setUp(self):
        self.meals = [meal(n) for n in range(1, 6)]
        self.addCleanup(self.start("iter_meals", side_effect=lambda: iter(self.meals)))
        self.addCleanup(self.start("ai_is_configured", return_value=True))
        self.ai = self.start_ai(return_value=ai_recipe())

    def start(self, name, **kwargs):
        patcher = patch(f"{MODULE}.{name}", **kwargs)
        patcher.start()
        return patcher.stop

    def start_ai(self, **kwargs):
        patcher = patch("importer.services.call_ai_json", **kwargs)
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def run_command(self, *args):
        out, err = StringIO(), StringIO()
        call_command("import_recipes", *args, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def ai_answers(self, *answers):
        self.ai.side_effect = list(answers)

    def test_imports_new_recipes_as_pending(self):
        self.ai_answers(*[ai_recipe(title_uk=f"Рецепт {n}") for n in range(1, 4)])

        output, _err = self.run_command("--limit", "3")

        self.assertEqual(Recipe.objects.count(), 3)
        self.assertEqual(set(Recipe.objects.values_list("status", flat=True)), {"pending"})
        self.assertIn("Імпортовано: 3, пропущено (вже є): 0, помилок: 0", output)

    def test_limit_stops_the_run(self):
        self.ai_answers(*[ai_recipe(title_uk=f"Рецепт {n}") for n in range(1, 3)])

        self.run_command("--limit", "2")

        self.assertEqual(self.ai.call_count, 2)
        self.assertEqual(Recipe.objects.count(), 2)

    def test_default_limit_is_twenty(self):
        self.meals = [meal(n) for n in range(1, 31)]
        self.ai_answers(*[ai_recipe(title_uk=f"Рецепт {n}") for n in range(1, 31)])

        self.run_command()

        self.assertEqual(Recipe.objects.count(), 20)

    def test_already_imported_recipes_are_skipped_without_calling_ai(self):
        Recipe.objects.create(title="Старий", source="imported", external_id="1")
        Recipe.objects.create(title="Старий 2", source="imported", external_id="2")
        self.ai_answers(*[ai_recipe(title_uk=f"Рецепт {n}") for n in range(3)])

        output, _err = self.run_command("--limit", "3")

        self.assertEqual(self.ai.call_count, 3)
        self.assertIn("Імпортовано: 3, пропущено (вже є): 2, помилок: 0", output)

    def test_skipped_recipes_do_not_count_towards_the_limit(self):
        Recipe.objects.create(title="Старий", source="imported", external_id="1")
        self.ai_answers(ai_recipe(title_uk="Новий"))

        self.run_command("--limit", "1")

        self.assertTrue(Recipe.objects.filter(title="Новий", external_id="2").exists())

    def test_rerun_does_not_duplicate(self):
        self.ai_answers(*[ai_recipe(title_uk=f"Рецепт {n}") for n in range(1, 6)])
        self.run_command("--limit", "5")
        self.ai.reset_mock()

        output, _err = self.run_command("--limit", "5")

        self.assertEqual(Recipe.objects.count(), 5)
        self.ai.assert_not_called()
        self.assertIn("Імпортовано: 0, пропущено (вже є): 5", output)

    def test_invalid_ai_answer_is_skipped_and_import_continues(self):
        self.ai_answers(
            ai_recipe(diet_tags=["keto"]),
            ai_recipe(title_uk="Добрий"),
        )

        output, err = self.run_command("--limit", "2")

        self.assertEqual(list(Recipe.objects.values_list("title", flat=True)), ["Добрий"])
        self.assertIn("Імпортовано: 1, пропущено (вже є): 0, помилок: 1", output)
        self.assertIn("Meal 1", err)

    def test_tag_outside_the_list_is_rejected(self):
        self.ai_answers(ai_recipe(diet_tags=["keto"]))

        self.run_command("--limit", "1")

        self.assertEqual(Recipe.objects.count(), 0)

    def test_unit_mismatch_counts_as_error(self):
        Product.objects.create(name="Буряк", unit="ml")
        self.ai_answers(ai_recipe())

        output, _err = self.run_command("--limit", "1")

        self.assertEqual(Recipe.objects.count(), 0)
        self.assertIn("помилок: 1", output)

    def test_one_failure_does_not_stop_the_others(self):
        self.ai_answers(AIError("HTTP 500"), ai_recipe(title_uk="Другий"), ai_recipe(title_uk="Третій"))

        output, _err = self.run_command("--limit", "3")

        self.assertEqual(Recipe.objects.count(), 2)
        self.assertIn("Імпортовано: 2, пропущено (вже є): 0, помилок: 1", output)

    def test_stops_after_three_ai_failures_in_a_row(self):
        self.ai_answers(*[AIError("недоступний")] * 5)

        with self.assertRaises(CommandError) as context:
            self.run_command("--limit", "5")

        self.assertEqual(self.ai.call_count, 3)
        self.assertIn("AI недоступний", str(context.exception))

    def test_new_product_is_created_once_for_several_recipes(self):
        answer = ai_recipe(ingredients=[{"name_uk": "Кефір", "amount": 200, "unit": "ml"}])
        self.ai_answers(answer, ai_recipe(
            title_uk="Інший", ingredients=[{"name_uk": "кефір", "amount": 100, "unit": "ml"}]
        ))

        self.run_command("--limit", "2")

        self.assertEqual(Product.objects.filter(name="Кефір").count(), 1)

    def test_dry_run_saves_nothing_but_reports(self):
        self.ai_answers(ai_recipe())

        output, _err = self.run_command("--limit", "1", "--dry-run")

        self.assertEqual(Recipe.objects.count(), 0)
        self.assertEqual(Product.objects.count(), 0)
        self.assertIn("[dry-run]", output)
        self.assertIn("Борщ з пампушками", output)
        self.assertIn("Імпортовано: 1", output)

    def test_dry_run_can_be_repeated_and_then_run_for_real(self):
        self.ai_answers(ai_recipe(), ai_recipe(title_uk="Справжній"))
        self.run_command("--limit", "1", "--dry-run")

        self.run_command("--limit", "1")

        self.assertEqual(list(Recipe.objects.values_list("title", flat=True)), ["Справжній"])

    def test_imported_recipe_passes_the_approval_checks(self):
        from recipes.services import validate_for_approval

        self.ai_answers(ai_recipe())
        self.run_command("--limit", "1")

        self.assertEqual(validate_for_approval(Recipe.objects.get()), [])

    def test_fetch_error_reports_partial_result_and_fails(self):
        def broken():
            yield self.meals[0]
            raise FetchError("HTTP 500")

        self.start("iter_meals", side_effect=broken)
        self.ai_answers(ai_recipe())
        out = StringIO()

        with self.assertRaises(CommandError):
            call_command("import_recipes", "--limit", "3", stdout=out, stderr=StringIO())

        self.assertEqual(Recipe.objects.count(), 1)
        self.assertIn("Імпортовано: 1", out.getvalue())

    def test_limit_below_one_is_rejected(self):
        with self.assertRaises(CommandError):
            self.run_command("--limit", "0")

    def test_missing_ai_keys_fail_before_any_request(self):
        self.start("ai_is_configured", return_value=False)

        with self.assertRaises(CommandError):
            self.run_command()

        self.ai.assert_not_called()

    def test_unknown_source_is_rejected(self):
        with self.assertRaises(CommandError):
            self.run_command("--source", "other")
