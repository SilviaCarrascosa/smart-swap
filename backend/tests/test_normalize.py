from decimal import Decimal

from smartswap.normalize import from_dynamo, product_from_off, recipe_from_mealdb, to_dynamo, tokens


def test_product_from_off_extracts_core_fields(yogurts):
    p = yogurts[0]
    assert p["barcode"] == "3000000000001"
    assert p["main_category"] == "en:flavoured-yogurts"
    assert p["nutriments"]["sugars"] == 14.0
    assert p["nutriscore"] == "d"
    assert p["vegetarian"] and not p["vegan"]
    assert "strawberry" in p["ingredient_tokens"]


def test_product_without_name_or_nutrition_is_rejected():
    assert product_from_off({"code": "123", "product_name": "", "nutriments": {}}) is None
    assert product_from_off({"code": "12345678", "product_name": "X", "nutriments": {"sugars_100g": 1}}) is None
    assert product_from_off({"code": "abc", "product_name": "X"}) is None


def test_energy_falls_back_to_kj():
    p = product_from_off({
        "code": "12345678", "product_name": "Bar", "categories_tags": ["en:bars"],
        "nutriments": {"energy_100g": 418.4, "sugars_100g": 1, "fat_100g": 1, "proteins_100g": 1},
    })
    assert p["nutriments"]["energy_kcal"] == 100.0


def test_dynamo_round_trip():
    data = {"a": 1.5, "b": [2.25, {"c": 3}], "d": None, "e": ""}
    dyn = to_dynamo(data)
    assert dyn["a"] == Decimal("1.5") and "d" not in dyn and "e" not in dyn
    assert from_dynamo(dyn) == {"a": 1.5, "b": [2.25, {"c": 3}]}


def test_tokens_drop_stopwords():
    assert tokens("Yogur de Fresa con Azúcar") == ["yogur", "fresa", "azúcar"]


def test_recipe_from_mealdb():
    r = recipe_from_mealdb({"idMeal": "1", "strMeal": "Pancakes", "strIngredient1": "Flour", "strMeasure1": "100g", "strIngredient2": "Sugar", "strIngredient3": ""})
    assert r["ingredients"] == [{"name": "Flour", "measure": "100g"}, {"name": "Sugar", "measure": ""}]
    assert "pancakes" in r["keywords"]
