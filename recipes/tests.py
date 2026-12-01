from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from django.contrib.auth.models import Permission
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from recipes.models import Product, RecipeIngredient, Unit
from recipes.services import approve_recipe, reject_recipe, validate_for_approval

from recipes.models import Category, DietTag, Product, Recipe, RecipeIngredient, Unit

User = get_user_model()

class CatalogTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.breakfast = Category.objects.create(
            name="Сніданки", slug="breakfast", kind=Category.Kind.MEAL_TYPE
        )
        cls.italian = Category.objects.create(
            name="Італійська кухня", slug="italian", kind=Category.Kind.CUISINE
        )
        cls.gluten_free, _ = DietTag.objects.get_or_create(
            slug="gluten_free", defaults={"name": "Без глютену"}
        )
        cls.vegetarian, _ = DietTag.objects.get_or_create(
            slug="vegetarian", defaults={"name": "Вегетаріанське"}
        )
        cls.cheese = Product.objects.create(name="Сир", unit=Unit.GRAM)
        cls.flour = Product.objects.create(name="Борошно", unit=Unit.GRAM)
        cls.syrnyky = Recipe.objects.create(
            title="Сирники",
            status=Recipe.Status.APPROVED,
            cooking_time_min=20,
            calories=320,
        )
        cls.syrnyky.categories.add(cls.breakfast)
        cls.syrnyky.diet_tags.add(cls.gluten_free, cls.vegetarian)
        RecipeIngredient.objects.create(
            recipe=cls.syrnyky, product=cls.cheese, amount=400, unit=Unit.GRAM
        )
        cls.pasta = Recipe.objects.create(
            title="Паста болоньєзе",
            status=Recipe.Status.APPROVED,
            cooking_time_min=60,
            calories=800,
        )
        cls.pasta.categories.add(cls.italian)
        cls.pasta.diet_tags.add(cls.vegetarian)
        RecipeIngredient.objects.create(
            recipe=cls.pasta, product=cls.flour, amount=200, unit=Unit.GRAM
        )
        cls.hidden = Recipe.objects.create(
            title="Чернетка", status=Recipe.Status.PENDING
        )
        cls.rejected = Recipe.objects.create(
            title="Відхилений", status=Recipe.Status.REJECTED
        )

    def titles(self, response):
        return [item["title"] for item in response.data["results"]]


class RecipeListTests(CatalogTestCase):
    def test_list_available_to_guest(self):
        response = self.client.get(reverse("recipe-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_only_approved_recipes_listed(self):
        response = self.client.get(reverse("recipe-list"))
        self.assertEqual(response.data["count"], 2)
        self.assertNotIn("Чернетка", self.titles(response))
        self.assertNotIn("Відхилений", self.titles(response))

    def test_search_is_case_insensitive_for_cyrillic(self):
        response = self.client.get(reverse("recipe-list"), {"search": "сирник"})
        self.assertEqual(self.titles(response), ["Сирники"])

    def test_search_uppercase_query(self):
        response = self.client.get(reverse("recipe-list"), {"search": "СИРНИКИ"})
        self.assertEqual(self.titles(response), ["Сирники"])

    def test_filter_by_category(self):
        response = self.client.get(reverse("recipe-list"), {"category": "italian"})
        self.assertEqual(self.titles(response), ["Паста болоньєзе"])

    def test_filter_by_single_diet_tag(self):
        response = self.client.get(reverse("recipe-list"), {"diet_tag": "vegetarian"})
        self.assertEqual(response.data["count"], 2)

    def test_filter_by_several_diet_tags_requires_all(self):
        response = self.client.get(
            reverse("recipe-list"), {"diet_tag": "vegetarian,gluten_free"}
        )
        self.assertEqual(self.titles(response), ["Сирники"])

    def test_filter_by_product(self):
        response = self.client.get(
            reverse("recipe-list"), {"product": self.cheese.id}
        )
        self.assertEqual(self.titles(response), ["Сирники"])

    def test_filter_by_max_time(self):
        response = self.client.get(reverse("recipe-list"), {"max_time": 30})
        self.assertEqual(self.titles(response), ["Сирники"])

    def test_filter_by_max_calories(self):
        response = self.client.get(reverse("recipe-list"), {"max_calories": 500})
        self.assertEqual(self.titles(response), ["Сирники"])

    def test_filters_combine(self):
        response = self.client.get(
            reverse("recipe-list"),
            {"diet_tag": "vegetarian", "max_time": 30, "category": "breakfast"},
        )
        self.assertEqual(self.titles(response), ["Сирники"])

    def test_ordering_ascending(self):
        response = self.client.get(reverse("recipe-list"), {"ordering": "calories"})
        self.assertEqual(self.titles(response), ["Сирники", "Паста болоньєзе"])

    def test_ordering_descending(self):
        response = self.client.get(reverse("recipe-list"), {"ordering": "-calories"})
        self.assertEqual(self.titles(response), ["Паста болоньєзе", "Сирники"])

    def test_no_duplicates_when_filtering_by_tag(self):
        response = self.client.get(reverse("recipe-list"), {"max_time": 30})
        self.assertEqual(len(response.data["results"]), response.data["count"])


class PaginationTests(CatalogTestCase):
    def test_pagination_fields_present(self):
        response = self.client.get(reverse("recipe-list"))
        for field in ("count", "next", "previous", "results"):
            self.assertIn(field, response.data)

    def test_custom_page_size(self):
        response = self.client.get(reverse("recipe-list"), {"page_size": 1})
        self.assertEqual(len(response.data["results"]), 1)
        self.assertIsNotNone(response.data["next"])

    def test_second_page(self):
        response = self.client.get(
            reverse("recipe-list"), {"page_size": 1, "page": 2}
        )
        self.assertEqual(len(response.data["results"]), 1)
        self.assertIsNotNone(response.data["previous"])

    def test_page_size_capped_at_max(self):
        response = self.client.get(reverse("recipe-list"), {"page_size": 999})
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_page_out_of_range(self):
        response = self.client.get(reverse("recipe-list"), {"page": 99})
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class RecipeDetailTests(CatalogTestCase):
    def test_detail_returns_ingredients(self):
        response = self.client.get(
            reverse("recipe-detail", args=[self.syrnyky.id])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["title"], "Сирники")
        self.assertEqual(len(response.data["ingredients"]), 1)
        self.assertEqual(response.data["ingredients"][0]["product"], "Сир")
        self.assertIn("instructions", response.data)

    def test_pending_recipe_not_available(self):
        response = self.client.get(reverse("recipe-detail", args=[self.hidden.id]))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class ReferenceDataTests(CatalogTestCase):
    def test_categories_list(self):
        response = self.client.get(reverse("category-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)

    def test_diet_tags_list(self):
        response = self.client.get(reverse("diet-tag-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        slugs = [tag["slug"] for tag in response.data]
        self.assertIn("gluten_free", slugs)
        self.assertIn("vegetarian", slugs)

    def test_products_list(self):
        response = self.client.get(reverse("product-list"))
        self.assertEqual(response.data["count"], 2)


class UserRecipeTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="author", password="StrongPass123"
        )
        cls.other = User.objects.create_user(
            username="stranger", password="StrongPass123"
        )
        cls.moderator = User.objects.create_user(
            username="mod", password="StrongPass123", is_staff=True
        )
        cls.category = Category.objects.create(
            name="Сніданки", slug="breakfast", kind=Category.Kind.MEAL_TYPE
        )
        cls.flour = Product.objects.create(name="Борошно", unit=Unit.GRAM)

    def setUp(self):
        self.client.force_authenticate(user=self.user)

    def payload(self, **overrides):
        data = {
            "title": "Новий рецепт",
            "instructions": "Змішати і подати.",
            "cooking_time_min": 15,
            "calories": 250,
            "servings": 2,
            "categories": [self.category.id],
            "diet_tags": [],
            "ingredients": [
                {"product": self.flour.id, "amount": 200, "unit": Unit.GRAM}
            ],
        }
        data.update(overrides)
        return data


class RecipeCreateTests(UserRecipeTestCase):
    def test_user_recipe_goes_to_moderation(self):
        response = self.client.post(reverse("recipe-list"), self.payload(), format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["status"], Recipe.Status.PENDING)

    def test_moderator_recipe_is_published(self):
        self.client.force_authenticate(user=self.moderator)
        response = self.client.post(reverse("recipe-list"), self.payload(), format="json")
        self.assertEqual(response.data["status"], Recipe.Status.APPROVED)

    def test_author_is_saved(self):
        self.client.post(reverse("recipe-list"), self.payload(), format="json")
        self.assertEqual(Recipe.objects.get().author, self.user)

    def test_ingredients_are_created(self):
        self.client.post(reverse("recipe-list"), self.payload(), format="json")
        self.assertEqual(RecipeIngredient.objects.count(), 1)

    def test_recipe_without_ingredients_rejected(self):
        response = self.client.post(
            reverse("recipe-list"), self.payload(ingredients=[]), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_wrong_unit_rejected(self):
        bad = [{"product": self.flour.id, "amount": 200, "unit": Unit.MILLILITER}]
        response = self.client.post(
            reverse("recipe-list"), self.payload(ingredients=bad), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_pending_recipe_not_in_catalog(self):
        self.client.post(reverse("recipe-list"), self.payload(), format="json")
        self.client.force_authenticate(user=None)
        response = self.client.get(reverse("recipe-list"))
        self.assertEqual(response.data["count"], 0)

    def test_authentication_required(self):
        self.client.force_authenticate(user=None)
        response = self.client.post(reverse("recipe-list"), self.payload(), format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class MyRecipesTests(UserRecipeTestCase):
    def setUp(self):
        super().setUp()
        self.recipe = Recipe.objects.create(
            title="Мій рецепт", author=self.user, status=Recipe.Status.PENDING
        )

    def test_list_shows_only_own_recipes(self):
        Recipe.objects.create(title="Чужий", author=self.other)
        response = self.client.get(reverse("my-recipe-list"))
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["title"], "Мій рецепт")

    def test_list_shows_status_and_comment(self):
        self.recipe.status = Recipe.Status.REJECTED
        self.recipe.review_comment = "Бракує інструкції"
        self.recipe.save()

        response = self.client.get(reverse("my-recipe-list"))
        row = response.data["results"][0]
        self.assertEqual(row["status"], Recipe.Status.REJECTED)
        self.assertEqual(row["review_comment"], "Бракує інструкції")

    def test_foreign_recipe_returns_404(self):
        foreign = Recipe.objects.create(title="Чужий", author=self.other)
        response = self.client.get(reverse("my-recipe-detail", args=[foreign.id]))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_can_edit_pending_recipe(self):
        response = self.client.patch(
            reverse("my-recipe-detail", args=[self.recipe.id]),
            {"title": "Інша назва"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.recipe.refresh_from_db()
        self.assertEqual(self.recipe.title, "Інша назва")

    def test_cannot_edit_approved_recipe(self):
        self.recipe.status = Recipe.Status.APPROVED
        self.recipe.save()
        response = self.client.patch(
            reverse("my-recipe-detail", args=[self.recipe.id]),
            {"title": "Інша назва"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_editing_rejected_returns_it_to_moderation(self):
        self.recipe.status = Recipe.Status.REJECTED
        self.recipe.review_comment = "Бракує інструкції"
        self.recipe.save()

        self.client.patch(
            reverse("my-recipe-detail", args=[self.recipe.id]),
            {"title": "Виправлено"},
            format="json",
        )
        self.recipe.refresh_from_db()
        self.assertEqual(self.recipe.status, Recipe.Status.PENDING)
        self.assertEqual(self.recipe.review_comment, "")

    def test_can_delete_pending_recipe(self):
        response = self.client.delete(
            reverse("my-recipe-detail", args=[self.recipe.id])
        )
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_cannot_delete_approved_recipe(self):
        self.recipe.status = Recipe.Status.APPROVED
        self.recipe.save()
        response = self.client.delete(
            reverse("my-recipe-detail", args=[self.recipe.id])
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class ModerationServiceTests(UserRecipeTestCase):
    """Функції, які викликає адмінка."""

    def make_recipe(self, with_category=True, with_ingredient=True, **fields):
        data = {
            "title": "Рецепт",
            "status": Recipe.Status.PENDING,
            "cooking_time_min": 20,
            "calories": 300,
        }
        data.update(fields)
        recipe = Recipe.objects.create(**data)
        if with_category:
            recipe.categories.add(self.category)
        if with_ingredient:
            RecipeIngredient.objects.create(
                recipe=recipe, product=self.flour, amount=100, unit=Unit.GRAM
            )
        return recipe

    def test_approve_sets_status_and_reviewer(self):
        recipe = self.make_recipe()
        approve_recipe(recipe, self.moderator)
        recipe.refresh_from_db()
        self.assertEqual(recipe.status, Recipe.Status.APPROVED)
        self.assertEqual(recipe.reviewed_by, self.moderator)
        self.assertIsNotNone(recipe.reviewed_at)

    def test_cannot_approve_without_category(self):
        recipe = self.make_recipe(with_category=False)
        with self.assertRaises(ValidationError):
            approve_recipe(recipe, self.moderator)
        recipe.refresh_from_db()
        self.assertEqual(recipe.status, Recipe.Status.PENDING)

    def test_cannot_approve_without_ingredients(self):
        recipe = self.make_recipe(with_ingredient=False)
        with self.assertRaises(ValidationError):
            approve_recipe(recipe, self.moderator)

    def test_cannot_approve_without_calories(self):
        recipe = self.make_recipe(calories=None)
        with self.assertRaises(ValidationError):
            approve_recipe(recipe, self.moderator)

    def test_cannot_approve_without_cooking_time(self):
        recipe = self.make_recipe(cooking_time_min=None)
        with self.assertRaises(ValidationError):
            approve_recipe(recipe, self.moderator)

    def test_validate_lists_all_problems(self):
        recipe = self.make_recipe(
            with_category=False, with_ingredient=False, calories=None
        )
        errors = validate_for_approval(recipe)
        self.assertEqual(len(errors), 3)

    def test_reject_requires_comment(self):
        recipe = self.make_recipe()
        with self.assertRaises(ValidationError):
            reject_recipe(recipe, self.moderator, "")
        with self.assertRaises(ValidationError):
            reject_recipe(recipe, self.moderator, "   ")

    def test_reject_saves_comment_and_reviewer(self):
        recipe = self.make_recipe()
        reject_recipe(recipe, self.moderator, "  Бракує інструкції  ")
        recipe.refresh_from_db()
        self.assertEqual(recipe.status, Recipe.Status.REJECTED)
        self.assertEqual(recipe.review_comment, "Бракує інструкції")
        self.assertEqual(recipe.reviewed_by, self.moderator)

    def test_approve_clears_old_comment(self):
        recipe = self.make_recipe(
            status=Recipe.Status.REJECTED, review_comment="Стара причина"
        )
        approve_recipe(recipe, self.moderator)
        recipe.refresh_from_db()
        self.assertEqual(recipe.review_comment, "")


class AdminAccessTests(UserRecipeTestCase):
    def test_regular_user_cannot_open_admin(self):
        self.client.force_authenticate(user=None)
        self.client.login(username="author", password="StrongPass123")
        response = self.client.get("/admin/", follow=True)
        self.assertNotContains(response, "Recipes")

    def test_moderator_can_open_recipes(self):
        self.client.force_authenticate(user=None)
        self.moderator.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="recipes", codename="view_recipe"
            )
        )
        self.client.login(username="mod", password="StrongPass123")
        response = self.client.get("/admin/recipes/recipe/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_moderator_cannot_open_users(self):
        self.client.force_authenticate(user=None)
        self.client.login(username="mod", password="StrongPass123")
        response = self.client.get("/admin/auth/user/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
