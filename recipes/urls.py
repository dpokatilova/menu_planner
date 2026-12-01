from django.urls import path

from recipes.views import (
    CategoryListView,
    DietTagListView,
    MyRecipeDetailView,
    MyRecipeListView,
    ProductListView,
    RecipeDetailView,
    RecipeListCreateView,
)

urlpatterns = [
    path("recipes/", RecipeListCreateView.as_view(), name="recipe-list"),
    path("recipes/mine/", MyRecipeListView.as_view(), name="my-recipe-list"),
    path("recipes/mine/<int:pk>/", MyRecipeDetailView.as_view(), name="my-recipe-detail"),
    path("recipes/<int:pk>/", RecipeDetailView.as_view(), name="recipe-detail"),
    path("categories/", CategoryListView.as_view(), name="category-list"),
    path("diet-tags/", DietTagListView.as_view(), name="diet-tag-list"),
    path("products/", ProductListView.as_view(), name="product-list"),
]
