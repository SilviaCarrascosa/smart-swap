"""Runtime configuration, read once from environment variables set by Terraform."""
import os


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


PRODUCTS_TABLE = _env("PRODUCTS_TABLE", "smartswap-products")
RECIPES_TABLE = _env("RECIPES_TABLE", "smartswap-recipes")
USERS_TABLE = _env("USERS_TABLE", "smartswap-users")
RATINGS_TABLE = _env("RATINGS_TABLE", "smartswap-ratings")
SEARCHES_TABLE = _env("SEARCHES_TABLE", "smartswap-searches")
USERNAMES_TABLE = _env("USERNAMES_TABLE", "smartswap-usernames")
FOLLOWS_TABLE = _env("FOLLOWS_TABLE", "smartswap-follows")
LIBRARY_TABLE = _env("LIBRARY_TABLE", "smartswap-library")
DATA_BUCKET = _env("DATA_BUCKET", "smartswap-data")
CACHE_QUEUE_URL = _env("CACHE_QUEUE_URL", "")
REPORT_TOPIC_ARN = _env("REPORT_TOPIC_ARN", "")

# "auto": try Bedrock, fall back to rules if it is not available (Learner Lab).
# "live": always Bedrock (errors fall back to rules but are logged as errors).
# "mock": never call Bedrock.
BEDROCK_MODE = _env("BEDROCK_MODE", "auto").lower()
BEDROCK_MODEL_ID = _env("BEDROCK_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0")

OFF_BASE_URL = _env("OFF_BASE_URL", "https://world.openfoodfacts.org")
OFF_SEARCH_URL = _env("OFF_SEARCH_URL", "https://search.openfoodfacts.org")
SPOONACULAR_API_KEY = _env("SPOONACULAR_API_KEY", "")
MEALDB_BASE_URL = _env("MEALDB_BASE_URL", "https://www.themealdb.com/api/json/v1/1")
USER_AGENT = _env("USER_AGENT", "SmartSwap/1.0 (ESADE Cloud Solutions student project)")

UPLOAD_PREFIX = "uploads/"
RAW_PREFIX = "raw/"
INDEX_KEY = "index/products.json"

SEARCH_HISTORY_TTL_DAYS = int(_env("SEARCH_HISTORY_TTL_DAYS", "30"))
METRICS_NAMESPACE = _env("METRICS_NAMESPACE", "SmartSwap")
