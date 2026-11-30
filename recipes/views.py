from rest_framework import generics, permissions

from recipes.filters import RecipeFilter
from recipes.models import Category, DietTag, Product, Recipe
from recipes.pagination import RecipePagination
from rest_framework.exceptions import PermissionDenied
from recipes.serializers import (
    CategorySerializer,
    DietTagSerializer,
    ProductSerializer,
    RecipeDetailSerializer,
    RecipeListSerializer,
    MyRecipeSerializer,
    RecipeWriteSerializer,
)


class ApprovedRecipeQuerysetMixin:
    def get_queryset(self):
        return Recipe.objects.filter(status=Recipe.Status.APPROVED).prefetch_related("categories", "diet_tags")


class RecipeListCreateView(ApprovedRecipeQuerysetMixin, generics.ListCreateAPIView):
    pagination_class = RecipePagination
    filterset_class = RecipeFilter
    ordering_fields = ("cooking_time_min", "calories", "created_at")
    ordering = ("-created_at",)

    def get_permissions(self):
        if self.request.method == "POST":
            return [permissions.IsAuthenticated()]
        return [permissions.AllowAny()]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return RecipeWriteSerializer
        return RecipeListSerializer


class RecipeDetailView(ApprovedRecipeQuerysetMixin, generics.RetrieveAPIView):
    serializer_class = RecipeDetailSerializer
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        return super().get_queryset().prefetch_related("ingredients__product")


class MyRecipeListView(generics.ListAPIView):
    serializer_class = MyRecipeSerializer
    pagination_class = RecipePagination

    def get_queryset(self):
        return (
            Recipe.objects.filter(author=self.request.user)
            .prefetch_related("categories", "diet_tags", "ingredients__product")
        )


class MyRecipeDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Редагувати й видаляти можна лише поки рецепт не схвалено."""

    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return Recipe.objects.filter(author=self.request.user)

    def get_serializer_class(self):
        if self.request.method == "GET":
            return MyRecipeSerializer
        return RecipeWriteSerializer

    @staticmethod
    def ensure_editable(recipe):
        if recipe.status == Recipe.Status.APPROVED:
            raise PermissionDenied("Схвалений рецепт редагувати не можна.")

    def perform_update(self, serializer):
        self.ensure_editable(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        self.ensure_editable(instance)
        instance.delete()
        

class CategoryListView(generics.ListAPIView):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None


class DietTagListView(generics.ListAPIView):
    queryset = DietTag.objects.all()
    serializer_class = DietTagSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None


class ProductListView(generics.ListAPIView):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = RecipePagination
