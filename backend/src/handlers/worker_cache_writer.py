"""SQS consumer: persists products discovered during user searches.

* Decouples user latency from DynamoDB writes (write-behind cache).
* SQS standard queues are at-least-once, so the same product can arrive twice
  (Lambda timeout after writing, or two users finding the same product). Writes
  are idempotent: conditional put keyed by barcode, only if newer.
* Failures are reported per message (ReportBatchItemFailures), so one bad
  message is retried alone and after 3 attempts lands in the DLQ (alarmed).
"""
import json

from smartswap import repository
from smartswap.observability import log, metric


def handler(event, _context):
    failures, written, skipped = [], 0, 0
    for record in event.get("Records", []):
        try:
            product = json.loads(record["body"])
            if not product.get("barcode") or "updated_at" not in product:
                raise ValueError("invalid product message")
            if repository.put_product_if_newer(product):
                written += 1
            else:
                skipped += 1
        except Exception as err:  # noqa: BLE001
            log("cache_write_failed", message_id=record.get("messageId"), error=repr(err))
            failures.append({"itemIdentifier": record["messageId"]})
    metric("CacheWrites", written)
    metric("CacheDuplicatesSkipped", skipped)
    return {"batchItemFailures": failures}
