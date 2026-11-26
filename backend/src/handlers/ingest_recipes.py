"""Step Functions task: refresh the recipe catalogue from TheMealDB."""
import datetime
import string
import time

from smartswap import external, repository
from smartswap.normalize import recipe_from_mealdb
from smartswap.observability import log, metric


def handler(_event, _context):
    meals = []
    for letter in string.ascii_lowercase:
        try:
            meals += external.mealdb_by_letter(letter)
        except Exception as err:  # noqa: BLE001 - one letter failing is not fatal
            log("mealdb_letter_failed", letter=letter, error=repr(err))
        time.sleep(0.2)  # be polite with a free API
    repository.put_json(f"raw/themealdb/{datetime.date.today().isoformat()}/meals.json", meals)
    recipes = [r for r in (recipe_from_mealdb(m) for m in meals) if r]
    stored = repository.put_recipes(recipes)
    metric("RecipesStored", stored)
    if not stored:
        raise RuntimeError("no recipes stored")
    return {"status": "OK", "recipes": stored}
