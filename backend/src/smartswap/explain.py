"""Explanations for recommendations: Amazon Bedrock with a rule-based fallback.

AWS Academy Learner Lab does not always grant Bedrock model access, so the
default mode is "auto": we try Bedrock once per Lambda container and, if it is
denied, every later call in that container uses the deterministic rules. The
response always says which engine produced the text (`explanation_source`).
"""
from __future__ import annotations

import json

from . import config
from .observability import log, metric
from .scoring import GOALS

NUTRIENT_LABEL = {
    "sugars": ("sugar", "g"),
    "energy_kcal": ("calories", "kcal"),
    "fat": ("fat", "g"),
    "saturated_fat": ("saturated fat", "g"),
    "salt": ("salt", "g"),
    "proteins": ("protein", "g"),
    "fiber": ("fibre", "g"),
}

_bedrock_available: bool | None = None  # per-container cache


def _fmt(v: float) -> str:
    return f"{v:.0f}" if v >= 100 else f"{v:.1f}".replace(".0", "")


def _pretty_category(tag: str) -> str:
    return (tag.split(":", 1)[-1] if tag else "").replace("-", " ")


def rule_explanation(original: dict, result: dict) -> str:
    cand = result["product"]
    o_n, c_n = original.get("nutriments") or {}, cand.get("nutriments") or {}
    parts = []
    for goal, change in result["changes"].items():
        if change is None:
            continue
        nutrient, direction, _ = GOALS[goal]
        label, unit = NUTRIENT_LABEL[nutrient]
        o, c = o_n.get(nutrient), c_n.get(nutrient)
        if o is None or c is None or abs(c - o) < 1e-9:
            continue
        pct = abs(c - o) / max(o, 1e-9) * 100 if o else 100
        word = "less" if c < o else "more"
        good = (direction < 0 and c < o) or (direction > 0 and c > o)
        if good:
            pct_txt = f"{pct:.0f}% {word} {label}" if o else f"{word} {label}"
            parts.append(f"{pct_txt} ({_fmt(c)} {unit} vs {_fmt(o)} {unit} per 100 g)")
    if len(parts) > 1:
        parts = [", ".join(parts[:-1]) + " and " + parts[-1]]
    text = f"{cand['name']} has " + (parts[0] if parts else "a better overall profile for your goals") + "."

    shared = sorted(set(original.get("ingredient_tokens") or []) & set(cand.get("ingredient_tokens") or []))[:3]
    if cand.get("main_category") == original.get("main_category"):
        text += f" It is in the same category ({_pretty_category(cand['main_category'])})"
        text += f" and shares key ingredients ({', '.join(shared)})," if shared else ","
        text += " so it should feel similar in taste and use."
    elif shared:
        text += f" It shares key ingredients ({', '.join(shared)}), so it is a close substitute."

    o_g, c_g = (original.get("nutriscore") or "").upper(), (cand.get("nutriscore") or "").upper()
    if o_g and c_g and c_g < o_g:
        text += f" Nutri-Score improves from {o_g} to {c_g}."
    if original.get("nova") and cand.get("nova") and cand["nova"] < original["nova"]:
        text += f" It is less processed (NOVA {cand['nova']} vs {original['nova']})."
    if result.get("unmet_goals"):
        misses = []
        for g in result["unmet_goals"]:
            nutrient = GOALS[g][0]
            o, c = o_n.get(nutrient), c_n.get(nutrient)
            pct = f" ({(c - o) / o * 100:+.0f}%)" if o else ""
            misses.append(f"{NUTRIENT_LABEL[nutrient][0]}{pct}")
        text += f" Warning: it does not meet your goal on {', '.join(misses)}."
    if result.get("regressions"):
        worse = ", ".join(NUTRIENT_LABEL[GOALS[g][0]][0] for g in result["regressions"])
        text += f" Heads-up: it has noticeably more {worse}."
    if result.get("rating", {}).get("count"):
        r = result["rating"]
        text += f" Community rating: {r['average']}/5 from {r['count']} users."
    return text


def _bedrock_explanations(original: dict, results: list, goals: list) -> dict:
    compact = lambda p: {  # noqa: E731
        "barcode": p["barcode"],
        "name": p["name"],
        "brand": p.get("brand"),
        "category": _pretty_category(p.get("main_category", "")),
        "nutriments_per_100g": p.get("nutriments"),
        "nutriscore": p.get("nutriscore"),
        "nova": p.get("nova"),
    }
    payload = {
        "user_goals": goals,
        "original": compact(original),
        "alternatives": [
            {**compact(r["product"]), "similarity": r["match_percent"], "regressions": r["regressions"]}
            for r in results
        ],
    }
    prompt = (
        "You are a nutrition assistant for the Smart Swap app. For each alternative, write 2 short, friendly, "
        "factual sentences explaining why it is a good swap for the original product given the user's goals. "
        "Use only the numbers provided, mention any regression honestly, no medical claims. "
        'Answer ONLY with JSON: {"<barcode>": "<explanation>", ...}.\n\n' + json.dumps(payload)
    )
    from .aws import client  # noqa: PLC0415

    resp = client("bedrock-runtime").converse(
        modelId=config.BEDROCK_MODEL_ID,
        messages=[{"role": "user", "content": [{"text": prompt}]}],
        inferenceConfig={"maxTokens": 800, "temperature": 0.3},
    )
    text = resp["output"]["message"]["content"][0]["text"]
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start : end + 1])


def explain(original: dict, results: list, goals: list) -> str:
    """Adds `explanation` to every result in place. Returns the engine used."""
    global _bedrock_available
    source = "rules"
    generated: dict = {}
    want_bedrock = config.BEDROCK_MODE in {"auto", "live"} and results and _bedrock_available is not False
    if want_bedrock:
        try:
            generated = _bedrock_explanations(original, results, goals)
            _bedrock_available, source = True, "bedrock"
        except Exception as err:  # noqa: BLE001 - AccessDenied, throttling, bad JSON...
            if config.BEDROCK_MODE == "auto":
                _bedrock_available = False
            log("bedrock_fallback", error=repr(err), mode=config.BEDROCK_MODE)
            metric("BedrockFallback")
    for r in results:
        text = generated.get(r["product"]["barcode"]) if isinstance(generated, dict) else None
        r["explanation"] = text if isinstance(text, str) and text.strip() else rule_explanation(original, r)
    metric("Explanations", len(results), source=source)
    return source


def _converse(prompt: str, max_tokens: int) -> str:
    from .aws import client  # noqa: PLC0415

    resp = client("bedrock-runtime").converse(
        modelId=config.BEDROCK_MODEL_ID,
        messages=[{"role": "user", "content": [{"text": prompt}]}],
        inferenceConfig={"maxTokens": max_tokens, "temperature": 0.4},
    )
    return resp["output"]["message"]["content"][0]["text"]


def ai_recipe(original: dict, prefs) -> dict | None:
    """A homemade version of the product written by Claude on Amazon Bedrock,
    tailored to the user's goals, diet and allergens. Returns None when Bedrock
    is unavailable (typical in Learner Lab) or the answer is not valid JSON."""
    global _bedrock_available
    if config.BEDROCK_MODE not in {"auto", "live"} or _bedrock_available is False:
        return None
    goals_txt = ", ".join(g.replace("_", " ") for g in prefs.goals)
    avoid = [a.split(":", 1)[-1] for a in prefs.exclude_allergens]
    diet = "vegan" if prefs.vegan else "vegetarian" if prefs.vegetarian else "no restriction"
    prompt = (
        "You are a nutritionist and home cook. Write ONE realistic homemade recipe that replaces this "
        f"store-bought product: {original['name']} ({_pretty_category(original.get('main_category', ''))}). "
        f"Per 100 g the product has: {json.dumps(original.get('nutriments'))}. "
        f"The user's goals: {goals_txt}. Diet: {diet}. Must not contain: {', '.join(avoid) or 'nothing'}. "
        "It must taste and be used like the product. Use grams or ml for every ingredient. "
        "Estimate nutrition per 100 g of the finished recipe honestly. "
        'Answer ONLY with JSON: {"name": str, "servings": int, "ready_in_minutes": int, '
        '"ingredients": [{"name": str, "measure": str}], "steps": [str], '
        '"nutrition_per_100g": {"energy_kcal": num, "sugars": num, "fat": num, "saturated_fat": num, '
        '"salt": num, "proteins": num, "fiber": num}, "why": str}'
    )
    try:
        text = _converse(prompt, 900)
        data = json.loads(text[text.find("{"): text.rfind("}") + 1])
        _bedrock_available = True
    except Exception as err:  # noqa: BLE001
        if config.BEDROCK_MODE == "auto" and "json" not in repr(err).lower():
            _bedrock_available = False
        log("ai_recipe_failed", error=repr(err))
        metric("AiRecipeFailed")
        return None
    metric("AiRecipes")
    return {
        "recipe_id": f"ai-{original['barcode']}",
        "name": str(data.get("name", ""))[:80],
        "category": "Created by AI",
        "area": f"Ready in {data.get('ready_in_minutes')} min, {data.get('servings')} servings" if data.get("ready_in_minutes") else "",
        "ingredients": [{"name": str(i.get("name", ""))[:60], "measure": str(i.get("measure", ""))[:30]} for i in data.get("ingredients", [])][:25],
        "instructions": " ".join(str(s) for s in data.get("steps", []))[:1500],
        "source": "ai",
        "why": str(data.get("why", ""))[:300],
        "nutrition_per_100g": {k: v for k, v in (data.get("nutrition_per_100g") or {}).items() if isinstance(v, (int, float))},
    }
