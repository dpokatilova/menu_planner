import logging
import os
import string
import time

import requests

logger = logging.getLogger(__name__)

BASE_URL = "https://www.themealdb.com/api/json/v1"
SEARCH_KEYS = string.ascii_lowercase + string.digits
REQUEST_DELAY = 1.0
TIMEOUT = 10
MAX_INGREDIENTS = 20


class FetchError(Exception):
    """Не вдалося отримати дані з TheMealDB: мережа, тайм-аут, HTTP-код, не JSON."""


def iter_meals(delay=REQUEST_DELAY):
    """Віддає страви за першою літерою назви, з паузою між запитами. Ліміт задає той, хто викликає."""
    for number, key in enumerate(SEARCH_KEYS):
        if number:
            time.sleep(delay)
        for raw in fetch_by_first_letter(key):
            meal = parse_meal(raw)
            if meal is None:
                logger.warning("TheMealDB: пропущено запис без id або назви")
                continue
            yield meal


def fetch_by_first_letter(letter):
    api_key = os.environ.get("THEMEALDB_API_KEY") or "1"
    url = f"{BASE_URL}/{api_key}/search.php"
    try:
        response = requests.get(url, params={"f": letter}, timeout=TIMEOUT)
    except requests.Timeout:
        raise FetchError("тайм-аут") from None
    except requests.RequestException as exc:
        raise FetchError(f"помилка мережі ({type(exc).__name__})") from None

    if response.status_code != 200:
        raise FetchError(f"HTTP {response.status_code}")
    try:
        data = response.json()
    except ValueError:
        raise FetchError("відповідь не є JSON") from None

    # Для літери без страв API повертає {"meals": null}.
    return (data or {}).get("meals") or []


def parse_meal(raw):
    external_id = str(raw.get("idMeal") or "").strip()
    title = (raw.get("strMeal") or "").strip()
    if not external_id or not title:
        return None
    return {
        "external_id": external_id,
        "title": title,
        "category": (raw.get("strCategory") or "").strip(),
        "area": (raw.get("strArea") or "").strip(),
        "instructions": (raw.get("strInstructions") or "").strip(),
        "image_url": (raw.get("strMealThumb") or "").strip(),
        "ingredients": extract_ingredients(raw),
    }


def extract_ingredients(raw):
    ingredients = []
    for number in range(1, MAX_INGREDIENTS + 1):
        name = (raw.get(f"strIngredient{number}") or "").strip()
        if not name:
            continue
        ingredients.append({"name": name, "measure": (raw.get(f"strMeasure{number}") or "").strip()})
    return ingredients
