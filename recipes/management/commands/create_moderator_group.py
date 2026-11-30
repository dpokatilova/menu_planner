from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

GROUP_NAME = "Модератори"

MODELS = ("recipe", "recipeingredient", "product", "category", "diettag")


class Command(BaseCommand):
    help = "Створює групу «Модератори» з правами на рецепти й довідники."

    def handle(self, *args, **options):
        group, created = Group.objects.get_or_create(name=GROUP_NAME)

        permissions = Permission.objects.filter(
            content_type__app_label="recipes",
            content_type__model__in=MODELS,
        )
        group.permissions.set(permissions)

        action = "Створено" if created else "Оновлено"
        self.stdout.write(f"{action} групу «{GROUP_NAME}»: прав {permissions.count()}.")
