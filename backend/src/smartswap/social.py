"""Usernames, followers, feed and saved-recipe folders (DynamoDB).

Tables
* usernames  pk username (lowercase)          -> user_id. A conditional put makes
             names unique even if two people ask for the same one at once.
* follows    pk follower_id, sk followee_id    + GSI followers-index (followee_id).
* library    pk user_id, sk "F#<folder>"         folder (name, count)
                     sk "R#<folder>#<recipe>"    saved recipe (a snapshot, because
                                                 Spoonacular/AI recipes are not in our DB)
* users      gains username, followers_count, following_count.
* recipes    GSI author-index (author, updated_at) for profiles and the feed.

Multi-item changes (claim a name, follow, delete a folder's counter) use
DynamoDB transactions so counters never drift from the real rows.
"""
from __future__ import annotations

import re
import time
import uuid

from . import config
from .aws import client, table
from .normalize import from_dynamo, to_dynamo

USERNAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9_.]{1,18})[a-z0-9]$")
RESERVED = {"admin", "root", "smartswap", "smart_swap", "support", "help", "api", "me", "null", "undefined", "anonymous"}
MAX_FOLDERS = 50
MAX_PER_FOLDER = 200


class Conflict(Exception):
    """Name taken, already following, folder full..."""


class Missing(Exception):
    pass


def normalize_username(name: str) -> str:
    return str(name or "").strip().lstrip("@").lower()


def valid_username(name: str) -> bool:
    return bool(USERNAME_RE.match(name)) and ".." not in name and name not in RESERVED


def _ser(item: dict) -> dict:
    from boto3.dynamodb.types import TypeSerializer  # noqa: PLC0415

    s = TypeSerializer()
    return {k: s.serialize(v) for k, v in to_dynamo(item).items()}


def _transact(items: list) -> None:
    from botocore.exceptions import ClientError  # noqa: PLC0415

    try:
        client("dynamodb").transact_write_items(TransactItems=items)
    except ClientError as err:
        if err.response["Error"]["Code"] == "TransactionCanceledException":
            raise Conflict(str(err)) from err
        raise


# --- usernames -------------------------------------------------------------------
def username_owner(name: str) -> str | None:
    item = table(config.USERNAMES_TABLE).get_item(Key={"username": normalize_username(name)}).get("Item")
    return item["user_id"] if item else None


def claim_username(user_id: str, name: str, current: str | None) -> str:
    """Give `name` to the user (and free their old one) atomically."""
    name = normalize_username(name)
    if not valid_username(name):
        raise ValueError("Use 3-20 characters: lowercase letters, numbers, dot or underscore.")
    if current == name:
        return name
    items = [
        {"Put": {
            "TableName": config.USERNAMES_TABLE,
            "Item": _ser({"username": name, "user_id": user_id, "created_at": int(time.time())}),
            "ConditionExpression": "attribute_not_exists(username)",
        }},
        {"Update": {
            "TableName": config.USERS_TABLE,
            "Key": _ser({"user_id": user_id}),
            "UpdateExpression": "SET username = :u, updated_at = :t",
            "ExpressionAttributeValues": _ser({":u": name, ":t": int(time.time())}),
        }},
    ]
    if current:
        items.append({"Delete": {
            "TableName": config.USERNAMES_TABLE,
            "Key": _ser({"username": current}),
            "ConditionExpression": "user_id = :me",
            "ExpressionAttributeValues": _ser({":me": user_id}),
        }})
    try:
        _transact(items)
    except Conflict as err:
        raise Conflict("That username is already taken.") from err
    return name


def rename_author(user_id: str, name: str) -> int:
    """Shared recipes show their author's username; keep it in sync after a change."""
    t, n = table(config.RECIPES_TABLE), 0
    for r in recipes_by(user_id, 200):
        t.update_item(Key={"recipe_id": r["recipe_id"]}, UpdateExpression="SET author_name = :n",
                      ExpressionAttributeValues={":n": name})
        n += 1
    return n


def public_user(user_id: str) -> dict:
    item = table(config.USERS_TABLE).get_item(
        Key={"user_id": user_id},
        ProjectionExpression="user_id, username, followers_count, following_count",
    ).get("Item") or {}
    item = from_dynamo(item)
    return {
        "user_id": user_id,
        "username": item.get("username", ""),
        "followers": int(item.get("followers_count", 0) or 0),
        "following": int(item.get("following_count", 0) or 0),
    }


# --- follows -----------------------------------------------------------------------
def is_following(follower: str, followee: str) -> bool:
    return "Item" in table(config.FOLLOWS_TABLE).get_item(Key={"follower_id": follower, "followee_id": followee})


def follow(follower: str, followee: str) -> None:
    if follower == followee:
        raise ValueError("You cannot follow yourself.")
    now = int(time.time())
    _transact([
        {"Put": {
            "TableName": config.FOLLOWS_TABLE,
            "Item": _ser({"follower_id": follower, "followee_id": followee, "created_at": now}),
            "ConditionExpression": "attribute_not_exists(follower_id)",
        }},
        {"Update": {"TableName": config.USERS_TABLE, "Key": _ser({"user_id": followee}),
                    "UpdateExpression": "ADD followers_count :one", "ExpressionAttributeValues": _ser({":one": 1})}},
        {"Update": {"TableName": config.USERS_TABLE, "Key": _ser({"user_id": follower}),
                    "UpdateExpression": "ADD following_count :one", "ExpressionAttributeValues": _ser({":one": 1})}},
    ])


def unfollow(follower: str, followee: str) -> None:
    _transact([
        {"Delete": {
            "TableName": config.FOLLOWS_TABLE,
            "Key": _ser({"follower_id": follower, "followee_id": followee}),
            "ConditionExpression": "attribute_exists(follower_id)",
        }},
        {"Update": {"TableName": config.USERS_TABLE, "Key": _ser({"user_id": followee}),
                    "UpdateExpression": "ADD followers_count :m", "ExpressionAttributeValues": _ser({":m": -1})}},
        {"Update": {"TableName": config.USERS_TABLE, "Key": _ser({"user_id": follower}),
                    "UpdateExpression": "ADD following_count :m", "ExpressionAttributeValues": _ser({":m": -1})}},
    ])


def following_ids(user_id: str, limit: int = 100) -> list:
    from boto3.dynamodb.conditions import Key  # noqa: PLC0415

    resp = table(config.FOLLOWS_TABLE).query(KeyConditionExpression=Key("follower_id").eq(user_id), Limit=limit)
    return [i["followee_id"] for i in resp.get("Items", [])]


def recipes_by(author_id: str, limit: int = 20) -> list:
    from boto3.dynamodb.conditions import Key  # noqa: PLC0415

    resp = table(config.RECIPES_TABLE).query(
        IndexName="author-index", KeyConditionExpression=Key("author").eq(author_id),
        ScanIndexForward=False, Limit=limit,
    )
    return from_dynamo(resp.get("Items", []))


def feed(user_id: str, per_author: int = 5, limit: int = 30) -> list:
    """Fan-out on READ: when you open the feed we ask for the latest recipes of
    each person you follow and merge them. Cheap to write, fine for up to ~100
    follows. Very large audiences would switch to fan-out on WRITE (an SQS
    worker copying each new recipe into every follower's feed)."""
    items = []
    for followee in following_ids(user_id):
        items.extend(recipes_by(followee, per_author))
    items.sort(key=lambda r: -int(r.get("updated_at", 0)))
    return items[:limit]


# --- library (folders) -----------------------------------------------------------------
def folders(user_id: str) -> list:
    from boto3.dynamodb.conditions import Key  # noqa: PLC0415

    resp = table(config.LIBRARY_TABLE).query(
        KeyConditionExpression=Key("user_id").eq(user_id) & Key("sk").begins_with("F#"))
    out = [{"folder_id": i["sk"][2:], "name": i["name"], "count": int(i.get("count", 0)), "created_at": int(i.get("created_at", 0))}
           for i in from_dynamo(resp.get("Items", []))]
    return sorted(out, key=lambda f: f["created_at"])


def create_folder(user_id: str, name: str) -> dict:
    if len(folders(user_id)) >= MAX_FOLDERS:
        raise Conflict(f"You can have up to {MAX_FOLDERS} folders.")
    folder = {"folder_id": uuid.uuid4().hex[:10], "name": name, "count": 0, "created_at": int(time.time())}
    table(config.LIBRARY_TABLE).put_item(Item=to_dynamo({
        "user_id": user_id, "sk": f"F#{folder['folder_id']}", "name": name, "count": 0, "created_at": folder["created_at"]}))
    return folder


def get_folder(user_id: str, folder_id: str) -> dict:
    item = table(config.LIBRARY_TABLE).get_item(Key={"user_id": user_id, "sk": f"F#{folder_id}"}).get("Item")
    if not item:
        raise Missing("Folder not found")
    return {"folder_id": folder_id, "name": item["name"], "count": int(item.get("count", 0))}


def rename_folder(user_id: str, folder_id: str, name: str) -> dict:
    get_folder(user_id, folder_id)
    table(config.LIBRARY_TABLE).update_item(
        Key={"user_id": user_id, "sk": f"F#{folder_id}"}, UpdateExpression="SET #n = :n",
        ExpressionAttributeNames={"#n": "name"}, ExpressionAttributeValues={":n": name})
    return get_folder(user_id, folder_id)


def folder_recipes(user_id: str, folder_id: str) -> list:
    from boto3.dynamodb.conditions import Key  # noqa: PLC0415

    t, kwargs, items = table(config.LIBRARY_TABLE), {
        "KeyConditionExpression": Key("user_id").eq(user_id) & Key("sk").begins_with(f"R#{folder_id}#")}, []
    while True:
        resp = t.query(**kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            break
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    out = [{**i.get("recipe", {}), "saved_at": int(i.get("saved_at", 0))} for i in from_dynamo(items)]
    return sorted(out, key=lambda r: -r["saved_at"])


def save_recipe(user_id: str, folder_id: str, recipe: dict) -> None:
    folder = get_folder(user_id, folder_id)
    if folder["count"] >= MAX_PER_FOLDER:
        raise Conflict(f"A folder holds up to {MAX_PER_FOLDER} recipes.")
    _transact([
        {"Put": {
            "TableName": config.LIBRARY_TABLE,
            "Item": _ser({"user_id": user_id, "sk": f"R#{folder_id}#{recipe['recipe_id']}", "recipe": recipe, "saved_at": int(time.time())}),
            "ConditionExpression": "attribute_not_exists(sk)",
        }},
        {"Update": {"TableName": config.LIBRARY_TABLE, "Key": _ser({"user_id": user_id, "sk": f"F#{folder_id}"}),
                    "UpdateExpression": "ADD #c :one", "ExpressionAttributeNames": {"#c": "count"},
                    "ExpressionAttributeValues": _ser({":one": 1})}},
    ])


def remove_recipe(user_id: str, folder_id: str, recipe_id: str) -> None:
    _transact([
        {"Delete": {
            "TableName": config.LIBRARY_TABLE, "Key": _ser({"user_id": user_id, "sk": f"R#{folder_id}#{recipe_id}"}),
            "ConditionExpression": "attribute_exists(sk)",
        }},
        {"Update": {"TableName": config.LIBRARY_TABLE, "Key": _ser({"user_id": user_id, "sk": f"F#{folder_id}"}),
                    "UpdateExpression": "ADD #c :m", "ExpressionAttributeNames": {"#c": "count"},
                    "ExpressionAttributeValues": _ser({":m": -1})}},
    ])


def delete_folder(user_id: str, folder_id: str) -> int:
    get_folder(user_id, folder_id)
    t = table(config.LIBRARY_TABLE)
    keys = [{"user_id": user_id, "sk": f"R#{folder_id}#{r['recipe_id']}"} for r in folder_recipes(user_id, folder_id)]
    with t.batch_writer() as batch:
        for k in keys:
            batch.delete_item(Key=k)
        batch.delete_item(Key={"user_id": user_id, "sk": f"F#{folder_id}"})
    return len(keys)
