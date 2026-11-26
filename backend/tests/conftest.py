import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "src")
sys.path.insert(0, os.path.abspath(ROOT))
os.environ.setdefault("BEDROCK_MODE", "mock")

import pytest  # noqa: E402

from smartswap.normalize import product_from_off  # noqa: E402


def off(code, name, cat, sugars, kcal, protein=3.0, fat=3.0, salt=0.1, fiber=0.0, grade="c", ingredients="milk, sugar", nova=4, extra_cats=(), analysis=("en:vegetarian",), allergens=("en:milk",)):
    return {
        "code": code,
        "product_name": name,
        "brands": "Brand" + code[-2:],
        "categories_tags": ["en:dairies", "en:fermented-foods", *extra_cats, cat],
        "compared_to_category": cat,
        "nutriments": {
            "sugars_100g": sugars, "energy-kcal_100g": kcal, "proteins_100g": protein,
            "fat_100g": fat, "salt_100g": salt, "fiber_100g": fiber, "saturated-fat_100g": fat / 2,
        },
        "nutriscore_grade": grade,
        "nova_group": nova,
        "ingredients_text": ingredients,
        "ingredients_analysis_tags": list(analysis),
        "allergens_tags": list(allergens),
        "unique_scans_n": 100,
    }


@pytest.fixture
def yogurts():
    cat = "en:flavoured-yogurts"
    raw = [
        off("3000000000001", "Strawberry yogurt", cat, 14.0, 110, grade="d", ingredients="milk, sugar, strawberry, cream"),
        off("3000000000002", "Strawberry greek yogurt light", cat, 6.0, 70, protein=8.0, grade="b", ingredients="milk, strawberry, sweetener"),
        off("3000000000003", "Plain skyr strawberry", cat, 4.0, 65, protein=10.0, grade="a", ingredients="skimmed milk, strawberry", nova=3),
        off("3000000000004", "Chocolate dessert", cat, 20.0, 160, grade="e", ingredients="milk, sugar, cocoa"),
        off("3000000000005", "Vegan soy strawberry", cat, 7.0, 75, grade="b", ingredients="soy, strawberry", analysis=("en:vegan",), allergens=("en:soybeans",)),
        off("3000000000006", "Salty strawberry yogurt", cat, 5.0, 80, salt=1.5, grade="c", ingredients="milk, strawberry, salt"),
    ]
    return [product_from_off(r) for r in raw]
