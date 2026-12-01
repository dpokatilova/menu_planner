from django.core.exceptions import ValidationError
from django.utils import timezone

from recipes.models import Recipe, Unit


def validate_for_approval(recipe):
    errors = []

    if not recipe.categories.exists():
        errors.append("потрібна хоча б одна категорія")
    if recipe.cooking_time_min is None:
        errors.append("не заповнений час приготування")
    if recipe.calories is None:
        errors.append("не заповнена калорійність")

    ingredients = list(recipe.ingredients.all())
    if not ingredients:
        errors.append("потрібен хоча б один інгредієнт")

    for ingredient in ingredients:
        if ingredient.amount is None or ingredient.amount <= 0:
            errors.append(f"кількість для «{ingredient.product}» має бути більшою за нуль")
        if ingredient.unit not in Unit.values:
            errors.append(f"невідома одиниця для «{ingredient.product}»")

    return errors


def approve_recipe(recipe, moderator):
    errors = validate_for_approval(recipe)
    if errors:
        raise ValidationError("; ".join(errors))

    recipe.status = Recipe.Status.APPROVED
    recipe.reviewed_by = moderator
    recipe.reviewed_at = timezone.now()
    recipe.review_comment = ""
    recipe.save()
    return recipe


def reject_recipe(recipe, moderator, comment):
    if not comment or not comment.strip():
        raise ValidationError("Для відхилення потрібен коментар.")

    recipe.status = Recipe.Status.REJECTED
    recipe.reviewed_by = moderator
    recipe.reviewed_at = timezone.now()
    recipe.review_comment = comment.strip()
    recipe.save()
    return recipe
