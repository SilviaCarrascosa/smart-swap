"""GET /health - public liveness probe (no auth, no data)."""
from smartswap import config
from smartswap.http_utils import api_handler


@api_handler
def handler(_event, _context):
    return 200, {"status": "ok", "service": "smart-swap", "bedrock_mode": config.BEDROCK_MODE}
