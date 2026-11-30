from rest_framework import serializers
from django.db import transaction

from recipes.models import Category, DietTag, Product, Recipe, RecipeIngredient


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ("id", "name", "slug", "kind")


class DietTagSerializer(serializers.ModelSerializer):
    class Meta:
        model = DietTag
        fields = ("id", "name", "slug")


class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = ("id", "name", "unit", "is_packaged", "package_size")


class RecipeIngredientSerializer(serializers.ModelSerializer):
    product = serializers.CharField(source="product.name", read_only=True)
    product_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = RecipeIngredient
        fields = ("product_id", "product", "amount", "unit")


class RecipeListSerializer(serializers.ModelSerializer):
    categories = CategorySerializer(many=True, read_only=True)
    diet_tags = DietTagSerializer(many=True, read_only=True)

    class Meta:
        model = Recipe
        fields = (
            "id",
            "title",
            "image_url",
            "cooking_time_min",
            "calories",
            "servings",
            "categories",
            "diet_tags",
        )


class RecipeDetailSerializer(RecipeListSerializer):
    ingredients = RecipeIngredientSerializer(many=True, read_only=True)

    class Meta(RecipeListSerializer.Meta):
        fields = RecipeListSerializer.Meta.fields + (
            "description",
            "instructions",
            "ingredients",
        )


class RecipeIngredientWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = RecipeIngredient
        fields = ("product", "amount", "unit")

    def validate(self, attrs):
        product = attrs["product"]
        if attrs["unit"] != product.unit:
            raise serializers.ValidationError(
                {"unit": f"Для «{product.name}» одиниця має бути {product.unit}."}
            )
        return attrs


class RecipeWriteSerializer(serializers.ModelSerializer):
    """Створення та редагування рецепта разом з інгредієнтами."""

    ingredients = RecipeIngredientWriteSerializer(many=True)

    class Meta:
        model = Recipe
        fields = (
            "id",
            "title",
            "description",
            "instructions",
            "image_url",
            "cooking_time_min",
            "calories",
            "servings",
            "categories",
            "diet_tags",
            "ingredients",
            "status",
        )
        read_only_fields = ("status",)

    def validate_ingredients(self, value):
        if not value:
            raise serializers.ValidationError("Потрібен хоча б один інгредієнт.")
        return value

    @transaction.atomic
    def create(self, validated_data):
        ingredients = validated_data.pop("ingredients")
        categories = validated_data.pop("categories", [])
        diet_tags = validated_data.pop("diet_tags", [])
        user = self.context["request"].user

        is_moderator = user.is_staff

        recipe = Recipe.objects.create(
            author=user,
            source=Recipe.Source.MODERATOR if is_moderator else Recipe.Source.USER,
            status=Recipe.Status.APPROVED if is_moderator else Recipe.Status.PENDING,
            **validated_data,
        )
        recipe.categories.set(categories)
        recipe.diet_tags.set(diet_tags)
        for ingredient in ingredients:
            RecipeIngredient.objects.create(recipe=recipe, **ingredient)
        return recipe

    @transaction.atomic
    def update(self, instance, validated_data):
        ingredients = validated_data.pop("ingredients", None)
        categories = validated_data.pop("categories", None)
        diet_tags = validated_data.pop("diet_tags", None)

        for field, value in validated_data.items():
            setattr(instance, field, value)
        if instance.status == Recipe.Status.REJECTED:
            instance.status = Recipe.Status.PENDING
            instance.review_comment = ""
        instance.save()

        if categories is not None:
            instance.categories.set(categories)
        if diet_tags is not None:
            instance.diet_tags.set(diet_tags)
        if ingredients is not None:
            instance.ingredients.all().delete()
            for ingredient in ingredients:
                RecipeIngredient.objects.create(recipe=instance, **ingredient)
        return instance


class MyRecipeSerializer(RecipeDetailSerializer):
    """Власні рецепти: зі статусом і коментарем модератора."""

    class Meta(RecipeDetailSerializer.Meta):
        fields = RecipeDetailSerializer.Meta.fields + (
            "status",
            "review_comment",
            "created_at",
        )
