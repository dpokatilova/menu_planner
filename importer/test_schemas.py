from decimal import Decimal

from django.test import TestCase

from importer.schemas import InvalidRecipeData, validate_recipe_data
from recipes.models import DietTag


def ai_recipe(**changes):
    data = {
        "title_uk": "Борщ з пампушками",
        "description_uk": "Класичний борщ.",
        "instructions_uk": "Зваріть бульйон і додайте овочі.",
        "cooking_time_min": 90,
        "calories_per_serving": 320,
        "diet_tags": ["lactose_free"],
        "ingredients": [{"name_uk": "Буряк", "amount": 300, "unit": "g"}],
    }
    data.update(changes)
    return data


class ValidateRecipeDataTests(TestCase):
    def assertInvalid(self, **changes):
        with self.assertRaises(InvalidRecipeData) as context:
            validate_recipe_data(ai_recipe(**changes))
        return context.exception.errors

    def test_valid_recipe_passes(self):
        data = validate_recipe_data(ai_recipe())

        self.assertEqual(data["title_uk"], "Борщ з пампушками")
        self.assertEqual(data["cooking_time_min"], 90)
        self.assertEqual(data["calories_per_serving"], 320)
        self.assertEqual(data["diet_tags"], [DietTag.objects.get(slug="lactose_free")])

    def test_ingredient_amount_is_rounded_to_two_places(self):
        data = validate_recipe_data(
            ai_recipe(ingredients=[{"name_uk": "Борошно", "amount": 33.333, "unit": "g"}])
        )

        self.assertEqual(data["ingredients"][0]["amount"], Decimal("33.33"))

    def test_missing_diet_tags_is_accepted(self):
        data = ai_recipe()
        del data["diet_tags"]

        self.assertEqual(validate_recipe_data(data)["title_uk"], "Борщ з пампушками")

    def test_empty_diet_tags_is_accepted(self):
        self.assertEqual(validate_recipe_data(ai_recipe(diet_tags=[]))["diet_tags"], [])

    def test_tag_outside_the_list_is_rejected(self):
        self.assertIn("diet_tags", self.assertInvalid(diet_tags=["keto"]))

    def test_one_bad_tag_among_good_ones_is_rejected(self):
        self.assertIn("diet_tags", self.assertInvalid(diet_tags=["vegan", "keto"]))

    def test_unit_outside_g_ml_pcs_is_rejected(self):
        self.assertInvalid(ingredients=[{"name_uk": "Борошно", "amount": 1, "unit": "cup"}])

    def test_zero_amount_is_rejected(self):
        self.assertInvalid(ingredients=[{"name_uk": "Сіль", "amount": 0, "unit": "g"}])

    def test_negative_amount_is_rejected(self):
        self.assertInvalid(ingredients=[{"name_uk": "Сіль", "amount": -5, "unit": "g"}])

    def test_amount_that_rounds_to_zero_is_rejected(self):
        self.assertInvalid(ingredients=[{"name_uk": "Сіль", "amount": 0.001, "unit": "g"}])

    def test_non_numeric_amount_is_rejected(self):
        self.assertInvalid(ingredients=[{"name_uk": "Сіль", "amount": "багато", "unit": "g"}])

    def test_boolean_amount_is_rejected(self):
        self.assertInvalid(ingredients=[{"name_uk": "Сіль", "amount": True, "unit": "g"}])

    def test_huge_amount_is_rejected(self):
        self.assertInvalid(ingredients=[{"name_uk": "Сіль", "amount": 10**7, "unit": "g"}])

    def test_numeric_string_amount_is_accepted(self):
        data = validate_recipe_data(ai_recipe(ingredients=[{"name_uk": "Сіль", "amount": "2.5", "unit": "g"}]))

        self.assertEqual(data["ingredients"][0]["amount"], Decimal("2.50"))

    def test_empty_ingredient_list_is_rejected(self):
        self.assertIn("ingredients", self.assertInvalid(ingredients=[]))

    def test_ingredient_without_name_is_rejected(self):
        self.assertInvalid(ingredients=[{"name_uk": "", "amount": 1, "unit": "g"}])

    def test_missing_title_is_rejected(self):
        data = ai_recipe()
        del data["title_uk"]

        with self.assertRaises(InvalidRecipeData):
            validate_recipe_data(data)

    def test_too_long_title_is_rejected(self):
        self.assertIn("title_uk", self.assertInvalid(title_uk="я" * 201))

    def test_blank_instructions_are_rejected(self):
        self.assertIn("instructions_uk", self.assertInvalid(instructions_uk=""))

    def test_blank_description_is_accepted(self):
        self.assertEqual(validate_recipe_data(ai_recipe(description_uk=""))["description_uk"], "")

    def test_float_calories_and_time_are_rounded(self):
        data = validate_recipe_data(ai_recipe(calories_per_serving=320.6, cooking_time_min=89.9))

        self.assertEqual(data["calories_per_serving"], 321)
        self.assertEqual(data["cooking_time_min"], 90)

    def test_zero_cooking_time_is_rejected(self):
        self.assertIn("cooking_time_min", self.assertInvalid(cooking_time_min=0))

    def test_unrealistic_calories_are_rejected(self):
        self.assertIn("calories_per_serving", self.assertInvalid(calories_per_serving=50000))

    def test_boolean_calories_are_rejected(self):
        self.assertIn("calories_per_serving", self.assertInvalid(calories_per_serving=True))

    def test_servings_are_optional(self):
        self.assertNotIn("servings", validate_recipe_data(ai_recipe()))

    def test_servings_are_rounded_and_limited(self):
        self.assertEqual(validate_recipe_data(ai_recipe(servings=3.6))["servings"], 4)
        self.assertIn("servings", self.assertInvalid(servings=0))
        self.assertIn("servings", self.assertInvalid(servings=500))


class InvalidRecipeDataSummaryTests(TestCase):
    def summary(self, **changes):
        with self.assertRaises(InvalidRecipeData) as context:
            validate_recipe_data(ai_recipe(**changes))
        return context.exception.summary

    def test_names_the_field_and_the_problem(self):
        self.assertIn("diet_tags", self.summary(diet_tags=["keto"]))

    def test_points_to_the_bad_ingredient(self):
        summary = self.summary(
            ingredients=[
                {"name_uk": "Сіль", "amount": 1, "unit": "g"},
                {"name_uk": "Сіль", "amount": 1, "unit": "cup"},
            ]
        )

        self.assertIn("ingredients.1.unit", summary)
        self.assertNotIn("ingredients.0", summary)

    def test_has_no_internal_class_names(self):
        self.assertNotIn("ErrorDetail", self.summary(diet_tags=["keto"]))
