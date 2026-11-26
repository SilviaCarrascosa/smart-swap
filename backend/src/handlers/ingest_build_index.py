"""Step Functions task: rebuild the S3 text-search index from DynamoDB."""
from smartswap import config, repository, search_index
from smartswap.observability import metric


def handler(_event, _context):
    entries = search_index.build(repository.scan_products_for_index())
    repository.put_json(config.INDEX_KEY, entries)
    metric("IndexEntries", len(entries))
    return {"status": "OK", "entries": len(entries)}
