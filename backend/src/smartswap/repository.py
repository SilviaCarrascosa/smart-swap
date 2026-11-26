"""Data access layer (DynamoDB, S3, SQS). Handlers only talk to this module,
which keeps them easy to unit-test with a fake repository."""
from __future__ import annotations

import json
import time
import uuid

from . import config
from .aws import client, table
from .normalize import from_dynamo, to_dynamo

AGG_SK = "#AGG"


# --- products -------------------------------------------------------------
def get_product(barcode: str) -> dict | None:
    item = table(config.PRODUCTS_TABLE).get_item(Key={"barcode": barcode}).get("Item")
    return from_dynamo(item) if item else None


def products_in_category(category: str, limit: int = 100) -> list:
    from boto3.dynamodb.conditions import Key  # noqa: PLC0415

    resp = table(config.PRODUCTS_TABLE).query(
        IndexName="category-index",
        KeyConditionExpression=Key("main_category").eq(category),
        ScanIndexForward=False,  # most popular first
        Limit=limit,
    )
    return from_dynamo(resp.get("Items", []))


def put_products(products: list) -> int:
    with table(config.PRODUCTS_TABLE).batch_writer(overwrite_by_pkeys=["barcode"]) as batch:
        for p in products:
            batch.put_item(Item=to_dynamo(p))
    return len(products)


def put_product_if_newer(product: dict) -> bool:
    """Idempotent write used by the SQS consumer (safe with duplicate messages)."""
    from botocore.exceptions import ClientError  # noqa: PLC0415

    try:
        table(config.PRODUCTS_TABLE).put_item(
            Item=to_dynamo(product),
            ConditionExpression="attribute_not_exists(barcode) OR updated_at < :u",
            ExpressionAttributeValues={":u": product["updated_at"]},
        )
        return True
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def scan_products_for_index() -> list:
    t = table(config.PRODUCTS_TABLE)
    kwargs = {
        "ProjectionExpression": "barcode, #n, brand, main_category, popularity, nutriscore, image_url",
        "ExpressionAttributeNames": {"#n": "name"},
    }
    items = []
    while True:
        resp = t.scan(**kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            return from_dynamo(items)
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def enqueue_products(products: list) -> None:
    if not config.CACHE_QUEUE_URL or not products:
        return
    sqs = client("sqs")
    for i in range(0, len(products), 10):
        chunk = products[i : i + 10]
        sqs.send_message_batch(
            QueueUrl=config.CACHE_QUEUE_URL,
            Entries=[{"Id": str(n), "MessageBody": json.dumps(p)} for n, p in enumerate(chunk)],
        )


# --- recipes --------------------------------------------------------------
_recipes_cache = {"at": 0.0, "items": []}


def all_recipes() -> list:
    if _recipes_cache["items"] and time.time() - _recipes_cache["at"] < 60:
        return _recipes_cache["items"]
    t, kwargs, items = table(config.RECIPES_TABLE), {}, []
    while True:
        resp = t.scan(**kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            break
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    _recipes_cache.update(at=time.time(), items=from_dynamo(items))
    return _recipes_cache["items"]


def put_recipe(recipe: dict) -> None:
    table(config.RECIPES_TABLE).put_item(Item=to_dynamo(recipe))
    _recipes_cache["at"] = 0.0


def recipes_by_author(user_id: str) -> list:
    return [r for r in all_recipes() if r.get("author") == user_id]


def put_recipes(recipes: list) -> int:
    with table(config.RECIPES_TABLE).batch_writer(overwrite_by_pkeys=["recipe_id"]) as batch:
        for r in recipes:
            batch.put_item(Item=to_dynamo(r))
    return len(recipes)


# --- users ------------------------------------------------------------------
def get_profile(user_id: str) -> dict:
    item = table(config.USERS_TABLE).get_item(Key={"user_id": user_id}).get("Item")
    return from_dynamo(item) if item else {}


def put_profile(user_id: str, profile: dict) -> dict:
    item = {**profile, "user_id": user_id, "updated_at": int(time.time())}
    table(config.USERS_TABLE).put_item(Item=to_dynamo(item))
    return item


# --- ratings ----------------------------------------------------------------
def pair_key(original: str, alternative: str) -> str:
    return f"{original}#{alternative}"


def put_rating(user_id: str, original: dict, alternative: dict, stars: int) -> dict:
    t = table(config.RATINGS_TABLE)
    pk = pair_key(original["barcode"], alternative["barcode"])
    old = t.put_item(
        Item={"pair": pk, "sk": user_id, "stars": stars, "created_at": int(time.time())},
        ReturnValues="ALL_OLD",
    ).get("Attributes")
    delta_sum = stars - int(old["stars"]) if old else stars
    delta_count = 0 if old else 1
    resp = t.update_item(
        Key={"pair": pk, "sk": AGG_SK},
        UpdateExpression=(
            "ADD #s :ds, #c :dc SET agg_type = :t, original_name = :on, alternative_name = :an, "
            "original_barcode = :ob, alternative_barcode = :ab, alternative_image = :ai, updated_at = :u"
        ),
        ExpressionAttributeNames={"#s": "sum", "#c": "count"},
        ExpressionAttributeValues={
            ":ds": delta_sum, ":dc": delta_count, ":t": "AGG",
            ":on": original.get("name", ""), ":an": alternative.get("name", ""),
            ":ob": original["barcode"], ":ab": alternative["barcode"],
            ":ai": alternative.get("image_url", "") or "-", ":u": int(time.time()),
        },
        ReturnValues="ALL_NEW",
    )["Attributes"]
    total, count = int(resp["sum"]), max(int(resp["count"]), 1)
    from .scoring import RATING_PRIOR_MEAN, RATING_PRIOR_WEIGHT  # noqa: PLC0415

    bayes = (RATING_PRIOR_MEAN * RATING_PRIOR_WEIGHT + total) / (RATING_PRIOR_WEIGHT + count)
    from decimal import Decimal  # noqa: PLC0415

    t.update_item(
        Key={"pair": pk, "sk": AGG_SK},
        UpdateExpression="SET bayes = :b, average = :a",
        ExpressionAttributeValues={":b": Decimal(str(round(bayes, 3))), ":a": Decimal(str(round(total / count, 2)))},
    )
    return {"average": round(total / count, 2), "count": count, "bayes": round(bayes, 2)}


def rating_stats(original_barcode: str, alternative_barcodes: list) -> dict:
    if not alternative_barcodes:
        return {}
    from .aws import resource  # noqa: PLC0415

    keys = [{"pair": pair_key(original_barcode, b), "sk": AGG_SK} for b in alternative_barcodes[:100]]
    out = resource("dynamodb").batch_get_item(RequestItems={config.RATINGS_TABLE: {"Keys": keys}})
    stats = {}
    for item in out.get("Responses", {}).get(config.RATINGS_TABLE, []):
        item = from_dynamo(item)
        stats[item["pair"].split("#", 1)[1]] = {"sum": item.get("sum", 0), "count": item.get("count", 0)}
    return stats


def user_ratings(user_id: str, original_barcode: str, alternative_barcodes: list) -> dict:
    if not alternative_barcodes:
        return {}
    from .aws import resource  # noqa: PLC0415

    keys = [{"pair": pair_key(original_barcode, b), "sk": user_id} for b in alternative_barcodes[:100]]
    out = resource("dynamodb").batch_get_item(RequestItems={config.RATINGS_TABLE: {"Keys": keys}})
    return {
        i["pair"].split("#", 1)[1]: int(i["stars"])
        for i in out.get("Responses", {}).get(config.RATINGS_TABLE, [])
    }


def top_swaps(limit: int = 10) -> list:
    from boto3.dynamodb.conditions import Key  # noqa: PLC0415

    resp = table(config.RATINGS_TABLE).query(
        IndexName="top-index",
        KeyConditionExpression=Key("agg_type").eq("AGG"),
        ScanIndexForward=False,
        Limit=limit,
    )
    return from_dynamo(resp.get("Items", []))


# --- search history -----------------------------------------------------------
def save_search(user_id: str, summary: dict) -> None:
    now = time.time()
    item = {
        "user_id": user_id,
        "created_at": int(now * 1000),
        "expires_at": int(now + config.SEARCH_HISTORY_TTL_DAYS * 86400),
        **summary,
    }
    table(config.SEARCHES_TABLE).put_item(Item=to_dynamo(item))


def history(user_id: str, limit: int = 20) -> list:
    from boto3.dynamodb.conditions import Key  # noqa: PLC0415

    resp = table(config.SEARCHES_TABLE).query(
        KeyConditionExpression=Key("user_id").eq(user_id), ScanIndexForward=False, Limit=limit
    )
    return from_dynamo(resp.get("Items", []))


# --- S3 -------------------------------------------------------------------------
def put_json(key: str, data) -> None:
    client("s3").put_object(
        Bucket=config.DATA_BUCKET, Key=key, Body=json.dumps(data, default=str).encode("utf-8"),
        ContentType="application/json",
    )


def get_text(key: str) -> str:
    return client("s3").get_object(Bucket=config.DATA_BUCKET, Key=key)["Body"].read().decode("utf-8")


def presigned_upload(user_id: str, content_type: str) -> dict:
    ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[content_type]
    key = f"{config.UPLOAD_PREFIX}{user_id}/{uuid.uuid4().hex}.{ext}"
    url = client("s3").generate_presigned_url(
        "put_object",
        Params={"Bucket": config.DATA_BUCKET, "Key": key, "ContentType": content_type},
        ExpiresIn=300,
    )
    return {"uploadUrl": url, "imageKey": key, "expiresIn": 300}
