"""Step Functions task: download one Open Food Facts category into the S3 data
lake (raw/openfoodfacts/<date>/<category>.json).

Two modes, decided by the category's state file (state/ingestion/<category>.json,
written by ingest_process only after the products are safely in DynamoDB):
* backfill   - first time: up to 300 products, most popular first;
* incremental - every later run: products changed on Open Food Facts since the
  last successful run (newest first, stop when we reach older ones). Products
  that did not change are never downloaded again.

Robustness (Open Food Facts is a free, often overloaded service): pages of 50,
each retried up to 3 times (the third on OFF's newer search service); pages that
fail are skipped and the ones we got are kept. Only a backfill that got nothing
is a failure, so Step Functions retries it and the next run tries again."""
import datetime
import json
import time

from smartswap import external, repository
from smartswap.observability import log, metric

PAGE = 50
BACKFILL_PAGES_PER_UNIT = 3  # pages=2 in Terraform -> 6 pages -> up to 300 products
MAX_INCREMENTAL_PAGES = 10
OVERLAP_SECONDS = 86400  # re-check the last day, in case a run started mid-update


def state_key(category: str) -> str:
    return f"state/ingestion/{category.replace(':', '_')}.json"


def load_state(category: str) -> dict:
    try:
        return json.loads(repository.get_text(state_key(category)))
    except Exception:  # noqa: BLE001 - no state yet = first run for this category
        return {}


def fetch_page(category: str, country: str, page: int, sort_by: str) -> list:
    last_error = None
    for attempt, wait in enumerate((0, 5, 15)):
        time.sleep(wait)
        fn = external.off_search_category if attempt < 2 else external.off_search_category_fast
        try:
            return fn(category, country=country, page_size=PAGE, page=page, sort_by=sort_by)
        except (external.UpstreamError, external.RateLimited) as err:
            last_error = err
            log("ingest_page_retry", category=category, page=page, attempt=attempt + 1, error=repr(err))
    raise last_error


def handler(event, _context):
    category = event["category"]
    country = event.get("country", "")
    started_at = int(time.time())
    state = load_state(category)
    incremental = bool(state.get("backfilled")) and not event.get("force_backfill")
    since = int(state.get("last_success", 0)) - OVERLAP_SECONDS if incremental else 0
    max_pages = MAX_INCREMENTAL_PAGES if incremental else int(event.get("pages", 2)) * BACKFILL_PAGES_PER_UNIT
    sort_by = "last_modified_t" if incremental else "popularity_key"

    products, failed_pages, reached_old = [], 0, False
    for page in range(1, max_pages + 1):
        try:
            batch = fetch_page(category, country, page, sort_by)
        except Exception as err:  # noqa: BLE001
            failed_pages += 1
            log("ingest_page_failed", category=category, page=page, error=repr(err))
            break
        if incremental:
            fresh = [p for p in batch if int(p.get("last_modified_t") or 0) >= since]
            reached_old = len(fresh) < len(batch)
            batch = fresh
        products += batch
        if reached_old or len(batch) < PAGE:
            break
        time.sleep(3)  # stay under the API rate limit

    if not incremental and not products:
        raise external.UpstreamError(f"no products for {category}")
    if incremental and failed_pages and not products:
        raise external.UpstreamError(f"could not check {category} for changes")

    day = datetime.date.today().isoformat()
    key = f"raw/openfoodfacts/{day}/{category.replace(':', '_')}.json"
    repository.put_json(key, {"category": category, "country": country, "mode": "incremental" if incremental else "backfill",
                              "since": since, "products": products})
    metric("IngestFetched", len(products), category=category)
    log("ingest_fetch", category=category, mode="incremental" if incremental else "backfill",
        count=len(products), failed_pages=failed_pages, key=key)
    return {
        "category": category,
        "key": key,
        "fetched": len(products),
        "failed_pages": failed_pages,
        "mode": "incremental" if incremental else "backfill",
        "started_at": started_at,
        "complete": failed_pages == 0,
    }
