from django.test import TestCase

from importer.categories import categories_for_meal
from recipes.models import Category


def names(meal):
    return [c.name for c in categories_for_meal(meal)]


class CategoriesForMealTests(TestCase):
    def test_known_category_and_area_give_meal_type_and_cuisine(self):
        self.assertEqual(
            names({"category": "Dessert", "area": "French"}), ["Десерт", "Французька кухня"]
        )

    def test_breakfast_maps_to_breakfast(self):
        self.assertEqual(names({"category": "Breakfast", "area": ""})[0], "Сніданок")

    def test_other_categories_become_main_course(self):
        self.assertEqual(names({"category": "Seafood", "area": ""}), ["Основна страва"])

    def test_missing_category_becomes_main_course(self):
        self.assertEqual(names({"area": ""}), ["Основна страва"])

    def test_unknown_or_empty_area_gives_no_cuisine(self):
        self.assertEqual(len(categories_for_meal({"category": "Beef", "area": "Unknown"})), 1)
        self.assertEqual(len(categories_for_meal({"category": "Beef", "area": ""})), 1)

    def test_kinds_are_set(self):
        meal_type, cuisine = categories_for_meal({"category": "Starter", "area": "Greek"})

        self.assertEqual(meal_type.kind, Category.Kind.MEAL_TYPE)
        self.assertEqual(cuisine.kind, Category.Kind.CUISINE)

    def test_categories_are_reused_not_duplicated(self):
        categories_for_meal({"category": "Dessert", "area": "Italian"})
        categories_for_meal({"category": "Dessert", "area": "Italian"})

        self.assertEqual(Category.objects.count(), 2)

    def test_existing_category_with_same_slug_is_reused(self):
        existing = Category.objects.create(name="Мої десерти", slug="dessert", kind="meal_type")

        self.assertEqual(categories_for_meal({"category": "Dessert", "area": ""}), [existing])
