import os
from unittest.mock import Mock, call, patch

import requests
from django.test import SimpleTestCase

from importer.fetchers import (
    SEARCH_KEYS,
    FetchError,
    extract_ingredients,
    fetch_by_first_letter,
    iter_meals,
    parse_meal,
)


def fake_response(status=200, body=None):
    response = Mock()
    response.status_code = status
    response.json.return_value = body
    return response


def raw_meal(meal_id="52772", title="Teriyaki Chicken", **extra):
    return {
        "idMeal": meal_id,
        "strMeal": title,
        "strCategory": "Chicken",
        "strArea": "Japanese",
        "strInstructions": "Cook it.",
        "strMealThumb": "https://example.com/a.jpg",
        **extra,
    }


class ExtractIngredientsTests(SimpleTestCase):
    def test_pairs_ingredients_with_measures(self):
        raw = raw_meal(strIngredient1="Soy sauce", strMeasure1="3/4 cup", strIngredient2="Water", strMeasure2="1/2 cup")

        self.assertEqual(
            extract_ingredients(raw),
            [{"name": "Soy sauce", "measure": "3/4 cup"}, {"name": "Water", "measure": "1/2 cup"}],
        )

    def test_skips_empty_blank_and_null_ingredients(self):
        raw = raw_meal(strIngredient1="Salt", strIngredient2="", strIngredient3="  ", strIngredient4=None)

        self.assertEqual(extract_ingredients(raw), [{"name": "Salt", "measure": ""}])

    def test_strips_whitespace(self):
        raw = raw_meal(strIngredient1=" Flour ", strMeasure1=" 2 cups ")

        self.assertEqual(extract_ingredients(raw), [{"name": "Flour", "measure": "2 cups"}])

    def test_reads_up_to_twenty_ingredients(self):
        raw = {f"strIngredient{n}": f"Item {n}" for n in range(1, 22)}

        self.assertEqual(len(extract_ingredients(raw)), 20)

    def test_missing_measure_gives_empty_string(self):
        raw = raw_meal(strIngredient1="Salt", strMeasure1=None)

        self.assertEqual(extract_ingredients(raw)[0]["measure"], "")


class ParseMealTests(SimpleTestCase):
    def test_extracts_fields(self):
        meal = parse_meal(raw_meal(strIngredient1="Salt", strMeasure1="1 tsp"))

        self.assertEqual(meal["external_id"], "52772")
        self.assertEqual(meal["title"], "Teriyaki Chicken")
        self.assertEqual(meal["category"], "Chicken")
        self.assertEqual(meal["area"], "Japanese")
        self.assertEqual(meal["instructions"], "Cook it.")
        self.assertEqual(meal["image_url"], "https://example.com/a.jpg")
        self.assertEqual(meal["ingredients"], [{"name": "Salt", "measure": "1 tsp"}])

    def test_numeric_id_becomes_string(self):
        self.assertEqual(parse_meal(raw_meal(meal_id=52772))["external_id"], "52772")

    def test_missing_id_gives_none(self):
        self.assertIsNone(parse_meal({"strMeal": "No id"}))

    def test_missing_title_gives_none(self):
        self.assertIsNone(parse_meal({"idMeal": "1", "strMeal": "  "}))

    def test_null_optional_fields_become_empty(self):
        meal = parse_meal({"idMeal": "1", "strMeal": "A", "strCategory": None, "strArea": None})

        self.assertEqual((meal["category"], meal["area"], meal["image_url"]), ("", "", ""))


@patch("importer.fetchers.requests.get")
class FetchByFirstLetterTests(SimpleTestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_requests_the_letter_with_the_test_key_and_timeout(self, get):
        get.return_value = fake_response(body={"meals": []})

        fetch_by_first_letter("b")

        url = get.call_args.args[0]
        self.assertTrue(url.endswith("/1/search.php"))
        self.assertEqual(get.call_args.kwargs["params"], {"f": "b"})
        self.assertEqual(get.call_args.kwargs["timeout"], 10)

    @patch.dict(os.environ, {"THEMEALDB_API_KEY": "secret-key"}, clear=True)
    def test_uses_supporter_key_from_env(self, get):
        get.return_value = fake_response(body={"meals": []})

        fetch_by_first_letter("a")

        self.assertIn("/secret-key/", get.call_args.args[0])

    def test_returns_meals(self, get):
        get.return_value = fake_response(body={"meals": [raw_meal()]})

        self.assertEqual(fetch_by_first_letter("a"), [raw_meal()])

    def test_null_meals_gives_empty_list(self, get):
        get.return_value = fake_response(body={"meals": None})

        self.assertEqual(fetch_by_first_letter("x"), [])

    def test_empty_json_gives_empty_list(self, get):
        get.return_value = fake_response(body=None)

        self.assertEqual(fetch_by_first_letter("x"), [])

    def test_timeout_raises_fetch_error(self, get):
        get.side_effect = requests.Timeout()

        with self.assertRaises(FetchError):
            fetch_by_first_letter("a")

    def test_network_error_raises_fetch_error(self, get):
        get.side_effect = requests.ConnectionError("boom")

        with self.assertRaises(FetchError):
            fetch_by_first_letter("a")

    def test_http_error_raises_fetch_error(self, get):
        get.return_value = fake_response(status=500)

        with self.assertRaises(FetchError):
            fetch_by_first_letter("a")

    def test_invalid_json_raises_fetch_error(self, get):
        response = fake_response()
        response.json.side_effect = ValueError
        get.return_value = response

        with self.assertRaises(FetchError):
            fetch_by_first_letter("a")


@patch("importer.fetchers.time.sleep")
@patch("importer.fetchers.fetch_by_first_letter")
class IterMealsTests(SimpleTestCase):
    def test_goes_through_all_search_keys_in_order(self, fetch, sleep):
        fetch.return_value = []

        list(iter_meals())

        self.assertEqual(fetch.call_args_list, [call(key) for key in SEARCH_KEYS])

    def test_yields_parsed_meals(self, fetch, sleep):
        fetch.side_effect = lambda key: [raw_meal("1", "A")] if key == "a" else []

        meals = list(iter_meals())

        self.assertEqual([m["external_id"] for m in meals], ["1"])

    def test_skips_meals_without_id_or_title(self, fetch, sleep):
        fetch.side_effect = lambda key: [{"strMeal": "No id"}, raw_meal("2", "B")] if key == "a" else []

        meals = list(iter_meals())

        self.assertEqual([m["external_id"] for m in meals], ["2"])

    def test_pauses_between_requests_but_not_before_the_first(self, fetch, sleep):
        fetch.return_value = []

        list(iter_meals(delay=0.5))

        self.assertEqual(sleep.call_count, len(SEARCH_KEYS) - 1)
        sleep.assert_called_with(0.5)

    def test_is_lazy_and_stops_requesting_when_not_consumed(self, fetch, sleep):
        fetch.return_value = [raw_meal("1", "A")]

        meals = iter_meals()
        next(meals)

        self.assertEqual(fetch.call_count, 1)
        sleep.assert_not_called()

    def test_fetch_error_propagates(self, fetch, sleep):
        fetch.side_effect = FetchError("HTTP 500")

        with self.assertRaises(FetchError):
            list(iter_meals())
