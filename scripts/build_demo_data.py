"""Generate frontend/demo-data.js by running the REAL backend ranking code over a
small sample catalogue. The demo mode of the website (offline backup for the
presentation) therefore shows exactly what the backend would return.

    python3 scripts/build_demo_data.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend", "src"))
os.environ["BEDROCK_MODE"] = "mock"

from smartswap import search_index, service  # noqa: E402
from smartswap.normalize import product_from_off  # noqa: E402


def p(code, name, brand, cats, n, grade, nova, ingredients, analysis=("en:vegetarian",), allergens=()):
    sugars, kcal, fat, sat, salt, prot, fib = n
    return {
        "code": code, "product_name": name, "brands": brand, "categories_tags": list(cats),
        "compared_to_category": cats[-1],
        "nutriments": {"sugars_100g": sugars, "energy-kcal_100g": kcal, "fat_100g": fat, "saturated-fat_100g": sat,
                       "salt_100g": salt, "proteins_100g": prot, "fiber_100g": fib},
        "nutriscore_grade": grade, "nova_group": nova, "ingredients_text": ingredients,
        "ingredients_analysis_tags": list(analysis), "allergens_tags": list(allergens), "unique_scans_n": 500,
    }


Y = ("en:dairies", "en:fermented-foods", "en:yogurts", "en:fruit-yogurts", "en:strawberry-yogurts")
C = ("en:breakfasts", "en:cereals-and-their-products", "en:breakfast-cereals", "en:chocolate-cereals")
S = ("en:breakfasts", "en:spreads", "en:sweet-spreads", "en:cocoa-and-hazelnuts-spreads")
M = ("en:milk",)
CATALOG = [
    p("8400000000011", "Strawberry yogurt", "Prado", Y, (13.5, 105, 2.8, 1.8, 0.12, 3.2, 0.2), "d", 4, "whole milk, sugar, strawberry 8%, cream, modified starch, flavourings", allergens=M),
    p("8400000000012", "Strawberry skyr", "Nordal", Y, (5.1, 68, 0.2, 0.1, 0.1, 9.5, 0.3), "a", 3, "skimmed milk, strawberry 10%, sugar, lemon juice", allergens=M),
    p("8400000000013", "Greek-style strawberry yogurt 0%", "Prado", Y, (6.8, 74, 0.3, 0.2, 0.11, 7.9, 0.4), "b", 3, "skimmed milk, strawberry 9%, milk proteins, sweetener", allergens=M),
    p("8400000000014", "Strawberry kefir yogurt", "Monteverde", Y, (8.9, 82, 1.5, 1.0, 0.1, 4.1, 0.2), "c", 3, "milk, strawberry, sugar, kefir cultures", allergens=M),
    p("8400000000015", "Soy strawberry dessert", "VerdeVida", Y, (7.2, 79, 2.1, 0.4, 0.09, 3.8, 0.9), "b", 4, "soy base, strawberry 10%, sugar, calcium", analysis=("en:vegan",), allergens=("en:soybeans",)),
    p("8400000000016", "Strawberry cream dessert", "Dulcia", Y, (17.9, 152, 5.9, 3.9, 0.15, 2.9, 0.1), "e", 4, "milk, sugar, cream, strawberry, glucose syrup", allergens=M),
    p("8400000000021", "Choco crunch cereal", "Crujis", C, (31.0, 395, 4.5, 1.6, 0.6, 7.5, 4.8), "d", 4, "wheat flour, sugar, cocoa 6%, corn, glucose syrup, salt", analysis=("en:vegan",), allergens=("en:gluten",)),
    p("8400000000022", "Wholegrain cocoa flakes", "Avena Sol", C, (14.0, 368, 3.9, 1.0, 0.25, 10.5, 9.6), "a", 4, "wholegrain wheat, wholegrain oats, cocoa 5%, sugar", analysis=("en:vegan",), allergens=("en:gluten",)),
    p("8400000000023", "Cocoa oat granola, no added sugar", "Avena Sol", C, (6.5, 410, 13.0, 2.2, 0.05, 11.0, 8.9), "b", 3, "oats 70%, cocoa, sunflower oil, dates", analysis=("en:vegan",), allergens=("en:gluten",)),
    p("8400000000024", "Choco puffs", "Crujis", C, (35.0, 388, 2.9, 0.9, 0.5, 6.2, 3.0), "d", 4, "corn, sugar, cocoa, wheat flour, salt", analysis=("en:vegan",), allergens=("en:gluten",)),
    p("8400000000025", "Chocolate wheat squares", "Crujis", C, (21.0, 372, 2.5, 0.8, 0.45, 9.8, 8.0), "b", 4, "wholegrain wheat 85%, sugar, cocoa 4%", analysis=("en:vegan",), allergens=("en:gluten",)),
    p("8400000000031", "Cocoa hazelnut spread", "Dulcia", S, (56.3, 539, 30.9, 10.6, 0.1, 6.3, 3.4), "e", 4, "sugar, palm oil, hazelnuts 13%, skimmed milk powder, cocoa 7%", allergens=("en:nuts", "en:milk")),
    p("8400000000032", "Hazelnut cocoa spread, 30% less sugar", "Bosque", S, (35.0, 520, 34.0, 4.5, 0.05, 8.5, 6.0), "d", 4, "hazelnuts 30%, sugar, sunflower oil, cocoa 9%, milk powder", allergens=("en:nuts", "en:milk")),
    p("8400000000033", "Organic hazelnut & cocoa cream, no palm oil", "Bosque", S, (24.0, 545, 38.0, 4.0, 0.02, 11.0, 7.5), "d", 3, "hazelnuts 50%, cane sugar, cocoa 10%, cocoa butter", analysis=("en:vegan",), allergens=("en:nuts",)),
    p("8400000000034", "Chocolate peanut butter", "Maní", S, (12.0, 590, 46.0, 8.0, 0.4, 22.0, 7.0), "c", 3, "peanuts 85%, cocoa 8%, sugar, salt", analysis=("en:vegan",), allergens=("en:peanuts",)),
]
RECIPES = [
    {"recipe_id": "52854", "name": "Strawberry yogurt smoothie bowl", "source": "demo", "category": "Breakfast", "area": "Homemade", "image_url": "",
     "ingredients": [{"name": "Strawberries", "measure": "200g"}, {"name": "Milk", "measure": "150ml"}, {"name": "Sugar", "measure": "2 tbsp"}, {"name": "Double Cream", "measure": "50ml"}, {"name": "Oats", "measure": "30g"}],
     "instructions": "Blend the strawberries with the milk, yogurt and sugar until smooth. Pour into a bowl and top with oats and sliced fruit.",
     "keywords": ["strawberry", "yogurt", "smoothie", "breakfast", "milk", "sugar", "oats"]},
    {"recipe_id": "52855", "name": "Chocolate porridge", "source": "demo", "category": "Breakfast", "area": "Homemade", "image_url": "",
     "ingredients": [{"name": "Oats", "measure": "50g"}, {"name": "Milk", "measure": "250ml"}, {"name": "Chocolate", "measure": "20g"}, {"name": "Sugar", "measure": "1 tbsp"}, {"name": "Salt", "measure": "pinch"}],
     "instructions": "Simmer the oats in the milk for 5 minutes, stirring. Melt in the chocolate, sweeten and serve warm.",
     "keywords": ["chocolate", "porridge", "oat", "oats", "breakfast", "cereal", "milk", "cocoa"]},
    {"recipe_id": "52856", "name": "Healthy chocolate hazelnut spread", "category": "Breakfast", "area": "Ready in 15 min, 12 servings", "image_url": "",
     "source": "demo", "serving_grams": 20, "nutrition_per_100g": {"energy_kcal": 480, "sugars": 15.5, "fat": 41, "proteins": 12, "fiber": 8},
     "ingredients": [{"name": "Hazelnuts", "measure": "200 g"}, {"name": "Cocoa powder", "measure": "25 g"}, {"name": "Sugar", "measure": "40 g"}, {"name": "Milk", "measure": "60 ml"}, {"name": "Salt", "measure": "pinch"}],
     "instructions": "Roast the hazelnuts for 10 minutes, rub off the skins and blend until runny. Add cocoa, sweetener and milk and blend until smooth.",
     "keywords": ["hazelnut", "spread", "chocolate", "cocoa"]},
]


class Repo:
    def __init__(self):
        self.products = {x["barcode"]: x for x in (product_from_off(r) for r in CATALOG)}
        self.index = search_index.build(list(self.products.values()))

    def get_product(self, b): return self.products.get(b)
    def products_in_category(self, c, limit=100): return [x for x in self.products.values() if x["main_category"] == c]
    def enqueue_products(self, ps): pass
    def get_text(self, key): return json.dumps(self.index)
    def get_profile(self, uid): return {}
    def rating_stats(self, o, bs):
        return {"8400000000013": {"sum": 46, "count": 11}, "8400000000022": {"sum": 38, "count": 9}, "8400000000032": {"sum": 20, "count": 6}}
    def user_ratings(self, uid, o, bs): return {}
    def all_recipes(self): return RECIPES
    def save_search(self, uid, s): pass


class Ext:
    def off_product(self, b): return None
    def off_search_text(self, q, page_size=10): return []
    def off_search_category(self, c, page_size=50): return []


class Deps:
    repo, ext, vision = Repo(), Ext(), None


GOAL_SETS = [["less_sugar"], ["less_sugar", "less_calories"], ["less_sugar", "more_protein"], ["less_calories"], ["less_fat"], ["more_fiber"], ["less_sugar", "more_fiber"], ["more_protein"]]
QUERIES = {"yogurt": "8400000000011", "cereal": "8400000000021", "spread": "8400000000031"}

out = {"catalog": Deps.repo.index, "responses": {}}
for key, barcode in QUERIES.items():
    for goals in GOAL_SETS:
        res = service.find_swaps("demo", {"barcode": barcode, "overrides": {"goals": goals}}, Deps)
        out["responses"][f"{barcode}|{','.join(goals)}"] = res

out["top"] = {"swaps": [
    {"original": {"barcode": "8400000000011", "name": "Strawberry yogurt"}, "alternative": {"barcode": "8400000000013", "name": "Greek-style strawberry yogurt 0%", "image_url": ""}, "average": 4.18, "count": 11, "score": 3.96},
    {"original": {"barcode": "8400000000021", "name": "Choco crunch cereal"}, "alternative": {"barcode": "8400000000022", "name": "Wholegrain cocoa flakes", "image_url": ""}, "average": 4.22, "count": 9, "score": 3.92},
    {"original": {"barcode": "8400000000031", "name": "Cocoa hazelnut spread"}, "alternative": {"barcode": "8400000000032", "name": "Hazelnut cocoa spread, 30% less sugar", "image_url": ""}, "average": 3.33, "count": 6, "score": 3.22},
]}

dest = os.path.join(ROOT, "frontend", "demo-data.js")
with open(dest, "w", encoding="utf-8") as f:
    f.write("// Generated by scripts/build_demo_data.py from the real backend ranking code.\n")
    f.write("export const DEMO = " + json.dumps(out, indent=1) + ";\n")
print("wrote", dest, sum(len(v["alternatives"]) for v in out["responses"].values()), "alternatives")
