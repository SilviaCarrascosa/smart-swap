from smartswap import explain, recipes, search_index
from smartswap.scoring import Preferences, rank


def test_rule_explanations_mention_numbers(yogurts):
    results = rank(yogurts[0], yogurts, Preferences(goals=["less_sugar", "more_protein"]))
    engine = explain.explain(yogurts[0], results, ["less_sugar", "more_protein"])
    assert engine == "rules"
    text = results[0]["explanation"]
    assert "less sugar" in text and "per 100 g" in text and "same category" in text


def test_bedrock_failure_falls_back(monkeypatch, yogurts):
    monkeypatch.setattr(explain.config, "BEDROCK_MODE", "auto")
    monkeypatch.setattr(explain, "_bedrock_available", None)

    def boom(*_a, **_k):
        raise RuntimeError("AccessDeniedException")

    monkeypatch.setattr(explain, "_bedrock_explanations", boom)
    results = rank(yogurts[0], yogurts, Preferences(goals=["less_sugar"]))
    assert explain.explain(yogurts[0], results, ["less_sugar"]) == "rules"
    assert explain._bedrock_available is False
    assert all(r["explanation"] for r in results)


def test_bedrock_success(monkeypatch, yogurts):
    monkeypatch.setattr(explain.config, "BEDROCK_MODE", "auto")
    monkeypatch.setattr(explain, "_bedrock_available", None)
    results = rank(yogurts[0], yogurts, Preferences(goals=["less_sugar"]))
    monkeypatch.setattr(explain, "_bedrock_explanations", lambda *a: {r["product"]["barcode"]: "AI text" for r in results})
    assert explain.explain(yogurts[0], results, ["less_sugar"]) == "bedrock"
    assert results[0]["explanation"] == "AI text"


RECIPES = [
    {"recipe_id": "1", "name": "Strawberry Frozen Yogurt Bark", "keywords": [],
     "ingredients": [{"name": "Sugar", "measure": "2 tbsp"}, {"name": "Double Cream", "measure": "100ml"}, {"name": "Milk", "measure": "200ml"}]},
    {"recipe_id": "2", "name": "Beef Stew", "keywords": ["yogurt"], "ingredients": [{"name": "Yogurt", "measure": "1 cup"}]},
    {"recipe_id": "3", "name": "Nutella Pancakes", "keywords": ["nutella", "pancakes"], "ingredients": [{"name": "Nutella", "measure": "2 tbsp"}]},
    {"recipe_id": "4", "name": "Homemade Hazelnut Spread", "keywords": [], "ingredients": [{"name": "Hazelnuts", "measure": "200g"}, {"name": "Sugar", "measure": "50g"}]},
    {"recipe_id": "5", "name": "Carrot Cake", "keywords": [], "ingredients": [{"name": "Vegetable Oil", "measure": "250ml"}]},
]


def test_recipe_title_must_name_the_product_type(yogurts):
    out = recipes.suggest(yogurts[0], RECIPES, ["less_sugar", "less_fat"])
    assert [r["name"] for r in out] == ["Strawberry Frozen Yogurt Bark"]   # not the stew that only uses yogurt
    swaps = {s["ingredient"]: s["swap"] for s in out[0]["swaps"]}
    assert "Sugar" in swaps and "Greek yogurt" in swaps["Double Cream"]


def test_nutella_gets_homemade_spread_not_pancakes():
    nutella = {"name": "Nutella", "main_category": "en:cocoa-and-hazelnuts-spreads",
               "categories": ["en:spreads", "en:sweet-spreads", "en:cocoa-and-hazelnuts-spreads"]}
    assert [r["name"] for r in recipes.match(nutella, RECIPES)] == ["Homemade Hazelnut Spread"]
    cake = {"name": "Carrot cake", "main_category": "en:carrot-cakes", "categories": ["en:cakes", "en:carrot-cakes"]}
    assert [r["name"] for r in recipes.match(cake, RECIPES)] == ["Carrot Cake"]


def test_spoonacular_normalizer():
    r = recipes.from_spoonacular({
        "id": 7, "title": "Healthy Nutella", "image": "https://img.spoonacular.com/x.jpg", "readyInMinutes": 15, "servings": 8,
        "nutrition": {"nutrients": [{"name": "Calories", "amount": 120.4}, {"name": "Sugar", "amount": 6.2}, {"name": "Sodium", "amount": 40}],
                      "weightPerServing": {"amount": 40, "unit": "g"},
                      "ingredients": [{"name": "hazelnuts", "amount": 200, "unit": "g"}]},
        "analyzedInstructions": [{"steps": [{"step": "Roast."}, {"step": "Blend."}]}],
    })
    assert r["recipe_id"] == "sp-7" and r["nutrition_per_serving"]["sugars"] == 6.2
    assert r["nutrition_per_serving"]["salt"] == 0.1 and r["instructions"] == "Roast. Blend."
    assert r["ingredients"] == [{"name": "hazelnuts", "measure": "200 g"}]
    assert r["nutrition_per_100g"]["sugars"] == 15.5 and r["nutrition_per_100g"]["energy_kcal"] == 301.0


def test_ai_recipe_parsed_and_fallback(monkeypatch):
    from smartswap.scoring import Preferences
    monkeypatch.setattr(explain.config, "BEDROCK_MODE", "auto")
    monkeypatch.setattr(explain, "_bedrock_available", None)
    product = {"barcode": "1", "name": "Nocilla", "main_category": "en:cocoa-and-hazelnuts-spreads", "nutriments": {"sugars": 55}}
    monkeypatch.setattr(explain, "_converse", lambda p, n: 'Sure! {"name": "Sugar-free cocoa spread", "servings": 10, "ready_in_minutes": 15, '
                        '"ingredients": [{"name": "hazelnuts", "measure": "200 g"}], "steps": ["Roast.", "Blend."], '
                        '"nutrition_per_100g": {"sugars": 4, "energy_kcal": 520}, "why": "No added sugar."}')
    r = explain.ai_recipe(product, Preferences(goals=["less_sugar"]))
    assert r["source"] == "ai" and r["nutrition_per_100g"]["sugars"] == 4 and r["instructions"] == "Roast. Blend."

    def denied(p, n):
        raise RuntimeError("AccessDeniedException")

    monkeypatch.setattr(explain, "_converse", denied)
    monkeypatch.setattr(explain, "_bedrock_available", None)
    assert explain.ai_recipe(product, Preferences(goals=["less_sugar"])) is None
    assert explain._bedrock_available is False


def test_most_specific_swap_wins():
    r = {"ingredients": [{"name": "Sour Cream"}, {"name": "Coconut Milk"}]}
    swaps = recipes.healthy_swaps(r, ["less_fat", "less_saturated_fat"])
    assert swaps[0]["swap"] == "plain Greek yogurt"
    assert swaps[1]["swap"] == "light coconut milk"


def test_search_index(yogurts):
    entries = search_index.build(yogurts)
    hits = search_index.search(entries, "skyr strawberry")
    assert hits[0]["n"] == "Plain skyr strawberry"
    assert search_index.search(entries, "pizza") == []
    assert search_index.search(entries, "choco")[0]["n"] == "Chocolate dessert"


def test_short_words_do_not_match_longer_queries():
    entries = [
        {"b": "1", "n": "No", "br": "Mercadona", "c": "en:fruit-yogurts", "p": 999},
        {"b": "2", "n": "Nocilla Original", "br": "Nocilla", "c": "en:cocoa-and-hazelnuts-spreads", "p": 10},
        {"b": "3", "n": "Nutella Biscuits", "br": "Nutella", "c": "en:biscuits", "p": 500},
        {"b": "4", "n": "Nutella", "br": "Ferrero", "c": "en:cocoa-and-hazelnuts-spreads", "p": 400},
    ]
    assert search_index.search(entries, "nocilla")[0]["b"] == "2"
    assert search_index.search(entries, "nutella")[0]["b"] == "4"
