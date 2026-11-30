from django.contrib import admin, messages
from django.core.exceptions import ValidationError

from recipes.models import Category, DietTag, Product, Recipe, RecipeIngredient
from recipes.services import approve_recipe, reject_recipe


class RecipeIngredientInline(admin.TabularInline):
    model = RecipeIngredient
    extra = 1
    autocomplete_fields = ("product",)


class StatusFilter(admin.SimpleListFilter):
    """За замовчуванням показує чергу на перевірку, але дає подивитися все."""

    title = "статус"
    parameter_name = "status"

    def lookups(self, request, model_admin):
        return [*Recipe.Status.choices, ("all", "Усі")]

    def choices(self, changelist):
        for lookup, title in self.lookup_choices:
            yield {
                "selected": self.value() == str(lookup)
                or (self.value() is None and lookup == Recipe.Status.PENDING),
                "query_string": changelist.get_query_string(
                    {self.parameter_name: lookup}
                ),
                "display": title,
            }

    def queryset(self, request, queryset):
        value = self.value()
        if value is None:
            return queryset.filter(status=Recipe.Status.PENDING)
        if value == "all":
            return queryset
        return queryset.filter(status=value)


@admin.register(Recipe)
class RecipeAdmin(admin.ModelAdmin):
    list_display = ("title", "status", "source", "author", "reviewed_by", "created_at")
    list_filter = (StatusFilter, "source", "categories", "diet_tags")
    search_fields = ("title",)
    filter_horizontal = ("categories", "diet_tags")
    readonly_fields = ("reviewed_by", "reviewed_at", "created_at", "ai_enriched")
    inlines = [RecipeIngredientInline]
    actions = ["approve_selected", "reject_selected"]


    @admin.action(description="Схвалити вибрані рецепти")
    def approve_selected(self, request, queryset):
        approved = 0
        for recipe in queryset:
            try:
                approve_recipe(recipe, request.user)
                approved += 1
            except ValidationError as error:
                self.message_user(
                    request,
                    f"«{recipe.title}»: {error.message}",
                    level=messages.ERROR,
                )
        if approved:
            self.message_user(request, f"Схвалено рецептів: {approved}.")

    @admin.action(description="Відхилити вибрані рецепти")
    def reject_selected(self, request, queryset):
        rejected = 0
        for recipe in queryset:
            try:
                reject_recipe(recipe, request.user, recipe.review_comment)
                rejected += 1
            except ValidationError as error:
                self.message_user(
                    request,
                    f"«{recipe.title}»: {error.message} "
                    f"Заповніть поле «Коментар модератора» у рецепті.",
                    level=messages.ERROR,
                )
        if rejected:
            self.message_user(request, f"Відхилено рецептів: {rejected}.")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "is_packaged", "package_size", "unit", "shelf_life_days")
    list_filter = ("is_packaged",)
    search_fields = ("name",)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "kind")
    search_fields = ("name",)


@admin.register(DietTag)
class DietTagAdmin(admin.ModelAdmin):
    list_display = ("name", "slug")
    search_fields = ("name",)
