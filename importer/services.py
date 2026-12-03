from dataclasses import dataclass, field
from decimal import Decimal

from django.db import transaction

from ai.client import call_ai_json
from importer.categories import categories_for_meal
from importer.prompts import build_prompt
from importer.schemas import validate_recipe_data
from leftovers.names import normalize_name
from recipes.models import Product, Recipe, RecipeIngredient

DEFAULT_SERVINGS = 4


class UnitMismatch(Exception):
    """Одиниця інгредієнта не збігається з одиницею продукту."""


@dataclass
class ImportResult:
    title: str
    calories: int
    ingredient_count: int
    tags: list
    categories: list
    new_products: dict = field(default_factory=dict)


def enrich_with_ai(meal, diet_tag_slugs, known_products):
    system, user_prompt = build_prompt(meal, diet_tag_slugs, known_products)
    return validate_recipe_data(call_ai_json(system, user_prompt))


def save_recipe(meal, data, product_index, dry_run=False):
    """
    Зберігає рецепт зі статусом pending однією транзакцією.
    Нові продукти повертає в result.new_products: додати їх в індекс має той, хто викликає.
    """
    with transaction.atomic():
        new_products = {}
        amounts = {}
        for ingredient in data["ingredients"]:
            name = _clean_name(ingredient["name_uk"])
            key = normalize_name(name)
            product = product_index.get(key) or new_products.get(key)
            if product is None:
                product = Product.objects.create(name=name, unit=ingredient["unit"])
                new_products[key] = product
            elif product.unit != ingredient["unit"]:
                raise UnitMismatch(
                    f"«{product.name}»: AI дав {ingredient['unit']}, а в продукта {product.unit}"
                )
            product_amounts = amounts.setdefault(product, {})
            product_amounts[ingredient["unit"]] = (
                product_amounts.get(ingredient["unit"], Decimal("0")) + ingredient["amount"]
            )

        recipe = Recipe.objects.create(
            title=data["title_uk"],
            description=data["description_uk"],
            instructions=data["instructions_uk"],
            image_url=meal["image_url"][:500],
            cooking_time_min=data["cooking_time_min"],
            calories=data["calories_per_serving"],
            servings=data.get("servings", DEFAULT_SERVINGS),
            status=Recipe.Status.PENDING,
            source=Recipe.Source.IMPORTED,
            external_id=meal["external_id"],
            ai_enriched=True,
        )
        tags = list(data.get("diet_tags", []))
        recipe.diet_tags.set(tags)
        categories = categories_for_meal(meal)
        recipe.categories.set(categories)
        for product, by_unit in amounts.items():
            for unit, amount in by_unit.items():
                RecipeIngredient.objects.create(recipe=recipe, product=product, amount=amount, unit=unit)

        if dry_run:
            transaction.set_rollback(True)

    return ImportResult(
        title=recipe.title,
        calories=recipe.calories,
        ingredient_count=sum(len(by_unit) for by_unit in amounts.values()),
        tags=[tag.slug for tag in tags],
        categories=[category.name for category in categories],
        new_products=new_products,
    )


def _clean_name(name):
    name = " ".join(name.split())
    return name[:1].upper() + name[1:]
