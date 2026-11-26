"""Step Functions task: summarize the run and notify the team via SNS.

SNS is used for *operational* notifications to a handful of subscribers (the
team). It is not used to email every end user: that would need Amazon SES with
per-user preferences and a queue for throttling."""
import json

from smartswap import config
from smartswap.aws import client
from smartswap.observability import metric


def summarize(state: dict) -> dict:
    cats = state.get("categories") or []
    ok = [c for c in cats if c.get("status") == "OK"]
    failed = [c for c in cats if c.get("status") != "OK"]
    recipes = (state.get("recipes") or {}).get("result") or {}
    index = (state.get("index") or {}).get("result") or {}
    if cats and not ok:
        status = "FAILED"
    elif failed or state.get("recipesError"):
        status = "PARTIAL"
    else:
        status = "OK"
    return {
        "status": status,
        "categories_ok": len(ok),
        "categories_failed": [{"category": c.get("category"), "error": c.get("error")} for c in failed],
        "products_stored": sum(int(c.get("stored", 0)) for c in ok),
        "backfilled": [c.get("category") for c in ok if c.get("mode") == "backfill"],
        "incremental": {c.get("category"): int(c.get("stored", 0)) for c in ok if c.get("mode") == "incremental"},
        "recipes_stored": recipes.get("recipes", 0),
        "index_entries": index.get("entries", 0),
    }


def handler(event, _context):
    report = summarize(event)
    metric("IngestRuns", status=report["status"])
    if config.REPORT_TOPIC_ARN and event.get("notify", True) is not False:
        client("sns").publish(
            TopicArn=config.REPORT_TOPIC_ARN,
            Subject=f"[Smart Swap] Weekly ingestion {report['status']}",
            Message=json.dumps(report, indent=2),
        )
    return report
