from django.test import SimpleTestCase, TestCase

from leftovers.names import load_product_index, normalize_name
from recipes.models import Product


class NormalizeNameTests(SimpleTestCase):
    def test_ignores_case(self):
        self.assertEqual(normalize_name("СМЕТАНА"), normalize_name("сметана"))

    def test_collapses_and_trims_spaces(self):
        self.assertEqual(normalize_name("  Масло   вершкове "), "масло вершкове")

    def test_different_apostrophes_are_equal(self):
        self.assertEqual(normalize_name("м’ясо"), normalize_name("м'ясо"))

    def test_different_names_stay_different(self):
        self.assertNotEqual(normalize_name("Помідори"), normalize_name("Помідори консервовані"))


class LoadProductIndexTests(TestCase):
    def test_finds_product_by_normalized_name(self):
        product = Product.objects.create(name="Сметана")

        index = load_product_index()

        self.assertEqual(index[normalize_name("  сметана ")], product)

    def test_empty_database_gives_empty_index(self):
        self.assertEqual(load_product_index(), {})
