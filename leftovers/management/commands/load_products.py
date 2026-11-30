import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from leftovers.names import load_product_index, normalize_name
from recipes.models import Product, Unit

DEFAULT_FILE = Path(__file__).resolve().parents[2] / "data" / "products.json"
REQUIRED_KEYS = {"name", "is_packaged", "package_size", "unit", "shelf_life_days"}


class Command(BaseCommand):
    help = "Завантажує типові розміри упаковок із products.json. Повторний запуск безпечний."

    def add_arguments(self, parser):
        parser.add_argument("--file", default=str(DEFAULT_FILE), help="Шлях до JSON-файлу")

    def handle(self, *args, **options):
        entries = self.read_file(Path(options["file"]))
        errors = self.validate(entries)
        if errors:
            raise CommandError("Файл не завантажено:\n" + "\n".join(errors))

        created = updated = unchanged = 0
        with transaction.atomic():
            index = load_product_index()
            for entry in entries:
                values = self.to_values(entry)
                product = index.get(normalize_name(values["name"]))
                if product is None:
                    Product.objects.create(**values)
                    created += 1
                elif self.apply(product, values):
                    updated += 1
                else:
                    unchanged += 1

        self.stdout.write(f"Створено: {created}, оновлено: {updated}, без змін: {unchanged}")

    def read_file(self, path):
        if not path.exists():
            raise CommandError(f"Файл не знайдено: {path}")
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as exc:
            raise CommandError(f"Некоректний JSON: {exc}")
        if not isinstance(data, list):
            raise CommandError("Очікувався список продуктів")
        return data

    def validate(self, entries):
        errors = []
        seen = set()
        for number, entry in enumerate(entries, start=1):
            if not isinstance(entry, dict) or not REQUIRED_KEYS <= entry.keys():
                errors.append(f"#{number}: потрібні поля {sorted(REQUIRED_KEYS)}")
                continue
            label = f"#{number} {entry['name']!r}"

            name = entry["name"]
            if not isinstance(name, str) or not name.strip():
                errors.append(f"{label}: порожня назва")
            else:
                key = normalize_name(name)
                if key in seen:
                    errors.append(f"{label}: назва повторюється")
                seen.add(key)

            if entry["unit"] not in Unit.values:
                errors.append(f"{label}: unit має бути одним із {Unit.values}")
            if not isinstance(entry["is_packaged"], bool):
                errors.append(f"{label}: is_packaged має бути true або false")
            elif entry["is_packaged"] and not self.is_positive_number(entry["package_size"]):
                errors.append(f"{label}: для упакованого продукту потрібен package_size > 0")

            shelf = entry["shelf_life_days"]
            if shelf is not None and (isinstance(shelf, bool) or not isinstance(shelf, int) or shelf < 1):
                errors.append(f"{label}: shelf_life_days має бути цілим числом ≥ 1 або null")
        return errors

    @staticmethod
    def is_positive_number(value):
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            return False
        try:
            return Decimal(str(value)) > 0
        except InvalidOperation:
            return False

    @staticmethod
    def to_values(entry):
        size = entry["package_size"]
        return {
            "name": " ".join(entry["name"].split()),
            "is_packaged": entry["is_packaged"],
            "package_size": Decimal(str(size)) if size is not None else None,
            "unit": entry["unit"],
            "shelf_life_days": entry["shelf_life_days"],
        }

    @staticmethod
    def apply(product, values):
        changed = False
        for field, value in values.items():
            if getattr(product, field) != value:
                setattr(product, field, value)
                changed = True
        if changed:
            product.save()
        return changed
