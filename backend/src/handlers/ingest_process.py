"""Step Functions task: normalize a raw category file and upsert into DynamoDB."""
import json

from smartswap import repository
from smartswap.normalize import product_from_off
from smartswap.observability import metric


def handler(event, _context):
    raw = json.loads(repository.get_text(event["key"]))
    seen, products = set(), []
    for item in raw.get("products", []):
        p = product_from_off(item)
        if p and p["barcode"] not in seen:
            seen.add(p["barcode"])
            products.append(p)
    stored = repository.put_products(products) if products else 0
    metric("IngestStored", stored, category=event["category"])
    # Remember the run only once the products are safely in DynamoDB. An
    # incremental run that missed pages does not move the date forward, so
    # the next run looks at the same period again.
    if event.get("mode") == "backfill" or event.get("complete", True):
        repository.put_json(f"state/ingestion/{event['category'].replace(':', '_')}.json", {
            "backfilled": True,
            "last_success": event.get("started_at", 0),
            "last_mode": event.get("mode", "backfill"),
            "last_stored": stored,
        })
    return {
        "category": event["category"],
        "status": "OK",
        "mode": event.get("mode", "backfill"),
        "fetched": event.get("fetched", 0),
        "stored": stored,
        "skipped": event.get("fetched", 0) - stored,
    }
