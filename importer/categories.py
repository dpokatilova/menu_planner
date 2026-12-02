from recipes.models import Category

DEFAULT_MEAL_TYPE = ("main-course", "Основна страва")

MEAL_TYPES = {
    "Breakfast": ("breakfast", "Сніданок"),
    "Dessert": ("dessert", "Десерт"),
    "Starter": ("starter", "Закуска"),
    "Side": ("side-dish", "Гарнір"),
}

CUISINES = {
    "American": "Американська кухня",
    "British": "Британська кухня",
    "Canadian": "Канадська кухня",
    "Chinese": "Китайська кухня",
    "Croatian": "Хорватська кухня",
    "Dutch": "Нідерландська кухня",
    "Egyptian": "Єгипетська кухня",
    "Filipino": "Філіппінська кухня",
    "French": "Французька кухня",
    "Greek": "Грецька кухня",
    "Indian": "Індійська кухня",
    "Irish": "Ірландська кухня",
    "Italian": "Італійська кухня",
    "Jamaican": "Ямайська кухня",
    "Japanese": "Японська кухня",
    "Kenyan": "Кенійська кухня",
    "Malaysian": "Малайзійська кухня",
    "Mexican": "Мексиканська кухня",
    "Moroccan": "Марокканська кухня",
    "Polish": "Польська кухня",
    "Portuguese": "Португальська кухня",
    "Spanish": "Іспанська кухня",
    "Thai": "Тайська кухня",
    "Tunisian": "Туніська кухня",
    "Turkish": "Турецька кухня",
    "Ukrainian": "Українська кухня",
    "Uruguayan": "Уругвайська кухня",
    "Vietnamese": "В'єтнамська кухня",
}


def categories_for_meal(meal):
    """Категорії за полями TheMealDB: тип страви завжди, кухня лише якщо країна відома."""
    slug, name = MEAL_TYPES.get(meal.get("category"), DEFAULT_MEAL_TYPE)
    categories = [_get_category(slug, name, Category.Kind.MEAL_TYPE)]

    cuisine = CUISINES.get(meal.get("area"))
    if cuisine:
        slug = f"{meal['area'].lower()}-cuisine"
        categories.append(_get_category(slug, cuisine, Category.Kind.CUISINE))
    return categories


def _get_category(slug, name, kind):
    category, _ = Category.objects.get_or_create(slug=slug, defaults={"name": name, "kind": kind})
    return category
