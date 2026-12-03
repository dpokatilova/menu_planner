from unittest.mock import patch

from django.test import TestCase

from ai.client import AIError
from importer.schemas import InvalidRecipeData, validate_recipe_data
from importer.services import UnitMismatch, enrich_with_ai, save_recipe
from importer.test_schemas import ai_recipe
from leftovers.names import load_product_index
from recipes.models import Category, DietTag, Product, Recipe, RecipeIngredient

MEAL = {
    "external_id": "52772",
    "title": "Teriyaki Chicken",
    "category": "Chicken",
    "area": "Japanese",
    "instructions": "Cook it.",
    "image_url": "https://www.themealdb.com/images/a.jpg",
    "ingredients": [],
}


def ingredient(name, amount, unit="g"):
    return {"name_uk": name, "amount": amount, "unit": unit}


class SaveRecipeTests(TestCase):
    def save(self, meal=None, dry_run=False, index=None, **changes):
        data = validate_recipe_data(ai_recipe(**changes))
        index = load_product_index() if index is None else index
        return save_recipe(meal or MEAL, data, index, dry_run=dry_run)

    def test_recipe_is_saved_as_pending_imported_ai_enriched(self):
        self.save()

        recipe = Recipe.objects.get()
        self.assertEqual(recipe.status, Recipe.Status.PENDING)
        self.assertEqual(recipe.source, Recipe.Source.IMPORTED)
        self.assertTrue(recipe.ai_enriched)
        self.assertIsNone(recipe.author)
        self.assertEqual(recipe.external_id, "52772")

    def test_content_fields_come_from_ai_and_api(self):
        self.save()

        recipe = Recipe.objects.get()
        self.assertEqual(recipe.title, "Борщ з пампушками")
        self.assertEqual(recipe.instructions, "Зваріть бульйон і додайте овочі.")
        self.assertEqual(recipe.cooking_time_min, 90)
        self.assertEqual(recipe.calories, 320)
        self.assertEqual(recipe.image_url, "https://www.themealdb.com/images/a.jpg")

    def test_title_lower_is_filled_for_search(self):
        self.save()

        self.assertEqual(Recipe.objects.get().title_lower, "борщ з пампушками")

    def test_servings_from_ai(self):
        self.save(servings=2)

        self.assertEqual(Recipe.objects.get().servings, 2)

    def test_servings_default_to_four(self):
        self.save()

        self.assertEqual(Recipe.objects.get().servings, 4)

    def test_diet_tags_are_set(self):
        self.save(diet_tags=["vegan", "lactose_free"])

        slugs = set(Recipe.objects.get().diet_tags.values_list("slug", flat=True))
        self.assertEqual(slugs, {"vegan", "lactose_free"})

    def test_categories_are_assigned_from_api_fields(self):
        self.save()

        names = set(Recipe.objects.get().categories.values_list("name", flat=True))
        self.assertEqual(names, {"Основна страва", "Японська кухня"})

    def test_new_products_are_created_with_the_ingredient_unit(self):
        self.save(ingredients=[ingredient("Кефір", 200, "ml")])

        product = Product.objects.get(name="Кефір")
        self.assertEqual(product.unit, "ml")
        self.assertFalse(product.is_packaged)

    def test_new_product_name_is_capitalized_and_trimmed(self):
        self.save(ingredients=[ingredient("  червона   цибуля ", 100)])

        self.assertTrue(Product.objects.filter(name="Червона цибуля").exists())

    def test_existing_product_is_reused_ignoring_case(self):
        existing = Product.objects.create(name="буряк", unit="g")

        self.save(ingredients=[ingredient("Буряк", 300)])

        self.assertEqual(Product.objects.count(), 1)
        self.assertEqual(RecipeIngredient.objects.get().product, existing)

    def test_ingredient_rows_are_saved(self):
        self.save(ingredients=[ingredient("Буряк", 300), ingredient("Молоко", 200, "ml")])

        rows = {(i.product.name, str(i.amount), i.unit) for i in RecipeIngredient.objects.all()}
        self.assertEqual(rows, {("Буряк", "300.00", "g"), ("Молоко", "200.00", "ml")})

    def test_repeated_ingredient_is_merged(self):
        self.save(ingredients=[ingredient("Часник", 5), ingredient("часник", 10)])

        row = RecipeIngredient.objects.get()
        self.assertEqual(str(row.amount), "15.00")

    def test_unit_mismatch_with_existing_product_raises(self):
        Product.objects.create(name="Молоко", unit="ml")

        with self.assertRaises(UnitMismatch):
            self.save(ingredients=[ingredient("Молоко", 200, "g")])

    def test_unit_mismatch_inside_one_recipe_raises(self):
        with self.assertRaises(UnitMismatch):
            self.save(ingredients=[ingredient("Вода", 200, "ml"), ingredient("Вода", 5, "g")])

    def test_failed_recipe_leaves_nothing_behind(self):
        Product.objects.create(name="Молоко", unit="ml")

        with self.assertRaises(UnitMismatch):
            self.save(ingredients=[ingredient("Кефір", 100, "ml"), ingredient("Молоко", 200, "g")])

        self.assertEqual(Recipe.objects.count(), 0)
        self.assertEqual(Product.objects.count(), 1)
        self.assertEqual(Category.objects.count(), 0)

    def test_dry_run_saves_nothing(self):
        result = self.save(dry_run=True)

        self.assertEqual(result.title, "Борщ з пампушками")
        self.assertEqual(Recipe.objects.count(), 0)
        self.assertEqual(Product.objects.count(), 0)
        self.assertEqual(RecipeIngredient.objects.count(), 0)
        self.assertEqual(Category.objects.count(), 0)

    def test_result_describes_the_recipe(self):
        result = self.save(diet_tags=["vegan"])

        self.assertEqual(result.calories, 320)
        self.assertEqual(result.ingredient_count, 1)
        self.assertEqual(result.tags, ["vegan"])
        self.assertEqual(list(result.new_products), ["буряк"])

    def test_new_product_shared_by_two_recipes_is_created_once(self):
        index = load_product_index()
        first = self.save(index=index, ingredients=[ingredient("Кефір", 200, "ml")])
        index.update(first.new_products)

        second = self.save(
            index=index, meal={**MEAL, "external_id": "2"}, ingredients=[ingredient("кефір", 100, "ml")]
        )

        self.assertEqual(Product.objects.filter(name="Кефір").count(), 1)
        self.assertEqual(second.new_products, {})

    def test_same_external_id_cannot_be_saved_twice(self):
        from django.db import IntegrityError

        self.save()

        with self.assertRaises(IntegrityError):
            self.save()


@patch("importer.services.call_ai_json")
class EnrichWithAiTests(TestCase):
    def test_returns_validated_data(self, call_ai):
        call_ai.return_value = ai_recipe()

        data = enrich_with_ai(MEAL, ["vegan"], [])

        self.assertEqual(data["title_uk"], "Борщ з пампушками")
        self.assertEqual(data["diet_tags"], [DietTag.objects.get(slug="lactose_free")])

    def test_sends_recipe_in_the_prompt(self, call_ai):
        call_ai.return_value = ai_recipe()

        enrich_with_ai(MEAL, ["vegan"], [])

        _system, user_prompt = call_ai.call_args.args
        self.assertIn("Teriyaki Chicken", user_prompt)

    def test_ai_error_propagates(self, call_ai):
        call_ai.side_effect = AIError("тайм-аут")

        with self.assertRaises(AIError):
            enrich_with_ai(MEAL, [], [])

    def test_invalid_answer_raises(self, call_ai):
        call_ai.return_value = ai_recipe(diet_tags=["keto"])

        with self.assertRaises(InvalidRecipeData):
            enrich_with_ai(MEAL, [], [])
