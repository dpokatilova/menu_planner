from django.db import migrations

DIET_TAGS = [
    ("gluten_free", "Без глютену"),
    ("lactose_free", "Без лактози"),
    ("vegetarian", "Вегетаріанське"),
    ("vegan", "Веганське"),
    ("nut_free", "Без горіхів"),
]


def create_diet_tags(apps, schema_editor):
    DietTag = apps.get_model("recipes", "DietTag")
    for slug, name in DIET_TAGS:
        DietTag.objects.get_or_create(slug=slug, defaults={"name": name})


def remove_diet_tags(apps, schema_editor):
    DietTag = apps.get_model("recipes", "DietTag")
    DietTag.objects.filter(slug__in=[slug for slug, _ in DIET_TAGS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('recipes', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(create_diet_tags, remove_diet_tags),
    ]
