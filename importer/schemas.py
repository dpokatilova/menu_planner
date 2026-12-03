from decimal import ROUND_HALF_UP, Decimal

from rest_framework import serializers

from recipes.models import DietTag, Unit

MAX_AMOUNT = 100000


class InvalidRecipeData(Exception):
    def __init__(self, errors):
        super().__init__("Відповідь AI не пройшла перевірку")
        self.errors = errors

    @property
    def summary(self):
        return "; ".join(_flatten(self.errors))[:300]


def _flatten(errors, path=""):
    if isinstance(errors, dict):
        for key, value in errors.items():
            yield from _flatten(value, f"{path}.{key}" if path else str(key))
    elif isinstance(errors, list):
        for number, value in enumerate(errors):
            if isinstance(value, (dict, list)):
                yield from _flatten(value, f"{path}[{number}]")
            else:
                yield f"{path}: {value}"
    else:
        yield f"{path}: {errors}"


class RoundedIntegerField(serializers.FloatField):
    """AI інколи повертає 90.0 або 320.5: округлюємо, а не відкидаємо рецепт."""

    def to_internal_value(self, data):
        if isinstance(data, bool):
            self.fail("invalid")
        return int(round(super().to_internal_value(data)))


class AmountField(serializers.FloatField):
    def to_internal_value(self, data):
        if isinstance(data, bool):
            self.fail("invalid")
        value = Decimal(str(super().to_internal_value(data))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if value <= 0:
            raise serializers.ValidationError("Кількість має бути більшою за нуль.")
        return value


class IngredientSerializer(serializers.Serializer):
    name_uk = serializers.CharField(max_length=200)
    amount = AmountField(max_value=MAX_AMOUNT)
    unit = serializers.ChoiceField(choices=Unit.values)


class ImportedRecipeSerializer(serializers.Serializer):
    title_uk = serializers.CharField(max_length=200)
    description_uk = serializers.CharField(allow_blank=True)
    instructions_uk = serializers.CharField()
    cooking_time_min = RoundedIntegerField(min_value=1, max_value=1440)
    calories_per_serving = RoundedIntegerField(min_value=1, max_value=5000)
    servings = RoundedIntegerField(min_value=1, max_value=50, required=False)
    diet_tags = serializers.SlugRelatedField(
        many=True, slug_field="slug", queryset=DietTag.objects.all(), required=False
    )
    ingredients = IngredientSerializer(many=True, allow_empty=False)


def validate_recipe_data(data):
    serializer = ImportedRecipeSerializer(data=data)
    if not serializer.is_valid():
        raise InvalidRecipeData(serializer.errors)
    return serializer.validated_data
