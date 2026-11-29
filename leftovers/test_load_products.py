import json
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from leftovers.names import normalize_name
from recipes.models import Product


def entry(name="Сметана", packaged=True, size=250, unit="g", shelf=5):
    return {
        "name": name,
        "is_packaged": packaged,
        "package_size": size,
        "unit": unit,
        "shelf_life_days": shelf,
    }


class LoadProductsTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "products.json"

    def load(self, entries):
        self.path.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
        out = StringIO()
        call_command("load_products", file=str(self.path), stdout=out)
        return out.getvalue()

    def test_creates_products(self):
        output = self.load([entry(), entry("Вода", packaged=False, size=None, unit="ml", shelf=None)])

        self.assertEqual(Product.objects.count(), 2)
        self.assertIn("Створено: 2", output)

    def test_saves_all_fields(self):
        self.load([entry("Молоко", size=1000, unit="ml", shelf=5)])

        milk = Product.objects.get(name="Молоко")

        self.assertTrue(milk.is_packaged)
        self.assertEqual(milk.package_size, 1000)
        self.assertEqual(milk.unit, "ml")
        self.assertEqual(milk.shelf_life_days, 5)

    def test_rerun_does_not_duplicate(self):
        self.load([entry()])

        output = self.load([entry()])

        self.assertEqual(Product.objects.count(), 1)
        self.assertIn("Створено: 0, оновлено: 0, без змін: 1", output)

    def test_rerun_updates_changed_fields(self):
        self.load([entry(size=250)])

        output = self.load([entry(size=400)])

        self.assertEqual(Product.objects.get().package_size, 400)
        self.assertIn("оновлено: 1", output)

    def test_matches_existing_product_ignoring_case_and_spaces(self):
        Product.objects.create(name="  сметана ")

        self.load([entry("Сметана")])

        product = Product.objects.get()
        self.assertEqual(product.name, "Сметана")
        self.assertEqual(product.package_size, 250)

    def test_decimal_package_size(self):
        self.load([entry(size=0.5)])

        self.assertEqual(str(Product.objects.get().package_size), "0.50")

    def test_unknown_unit_fails_and_writes_nothing(self):
        with self.assertRaises(CommandError):
            self.load([entry("Добрий"), entry("Поганий", unit="kg")])

        self.assertEqual(Product.objects.count(), 0)

    def test_packaged_without_size_fails(self):
        with self.assertRaises(CommandError):
            self.load([entry(size=None)])

    def test_zero_package_size_fails(self):
        with self.assertRaises(CommandError):
            self.load([entry(size=0)])

    def test_invalid_shelf_life_fails(self):
        with self.assertRaises(CommandError):
            self.load([entry(shelf=0)])

    def test_duplicate_names_in_file_fail(self):
        with self.assertRaises(CommandError):
            self.load([entry("Сметана"), entry("  сметана")])

    def test_missing_field_fails(self):
        with self.assertRaises(CommandError):
            self.load([{"name": "Сметана"}])

    def test_missing_file_fails(self):
        with self.assertRaises(CommandError):
            call_command("load_products", file=str(self.path))

    def test_invalid_json_fails(self):
        self.path.write_text("{не json", encoding="utf-8")

        with self.assertRaises(CommandError):
            call_command("load_products", file=str(self.path))

    def test_not_a_list_fails(self):
        self.path.write_text('{"name": "Сметана"}', encoding="utf-8")

        with self.assertRaises(CommandError):
            call_command("load_products", file=str(self.path))


class DefaultProductsFileTests(TestCase):
    def setUp(self):
        call_command("load_products", stdout=StringIO())

    def test_has_between_30_and_50_products(self):
        self.assertTrue(30 <= Product.objects.count() <= 50)

    def test_every_packaged_product_has_size_and_shelf_life(self):
        packaged = Product.objects.filter(is_packaged=True)

        self.assertTrue(packaged.exists())
        for product in packaged:
            self.assertGreater(product.package_size, 0, product.name)
            self.assertIsNotNone(product.shelf_life_days, product.name)

    def test_names_are_unique_after_normalization(self):
        names = [normalize_name(p.name) for p in Product.objects.all()]

        self.assertEqual(len(names), len(set(names)))

    def test_rerun_is_safe(self):
        before = Product.objects.count()

        call_command("load_products", stdout=StringIO())

        self.assertEqual(Product.objects.count(), before)
