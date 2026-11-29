from recipes.models import Product

_APOSTROPHES = str.maketrans({"’": "'", "ʼ": "'", "`": "'", "´": "'"})


def normalize_name(name):
    return " ".join(name.translate(_APOSTROPHES).split()).casefold()


def load_product_index():
    return {normalize_name(product.name): product for product in Product.objects.all()}
