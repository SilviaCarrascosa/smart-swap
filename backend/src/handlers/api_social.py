"""Usernames, public profiles, follow/unfollow and the "Following" feed.

GET    /usernames/{username}           public: is the name available?
PUT    /profile/username               claim or change your username
GET    /users/{username}               public profile + their shared recipes
POST   /users/{username}/follow        follow
DELETE /users/{username}/follow        unfollow
GET    /feed                           latest recipes of the people you follow
"""
from smartswap import repository, social
from smartswap.http_utils import ApiError, api_handler, json_body, user_id
from smartswap.observability import metric


def _path(event, name: str) -> str:
    return social.normalize_username((event.get("pathParameters") or {}).get(name, ""))


def _card(r: dict, author: str) -> dict:
    return {
        "recipe_id": r.get("recipe_id"), "name": r.get("name"), "category": r.get("category", ""),
        "image_url": r.get("image_url", ""), "ingredients": r.get("ingredients", []),
        "instructions": (r.get("instructions") or "")[:1500], "community": True, "source": "community",
        "author_name": author, "author": r.get("author"), "updated_at": r.get("updated_at", 0),
    }


def username_available(event):
    name = _path(event, "username")
    if not social.valid_username(name):
        return 200, {"username": name, "available": False, "reason": "invalid"}
    return 200, {"username": name, "available": social.username_owner(name) is None}


def claim(event):
    uid = user_id(event)
    wanted = json_body(event).get("username", "")
    current = repository.get_profile(uid).get("username")
    try:
        name = social.claim_username(uid, wanted, current)
    except ValueError as err:
        raise ApiError(400, str(err)) from err
    except social.Conflict as err:
        raise ApiError(409, "That username is already taken.") from err
    social.rename_author(uid, name)
    metric("UsernamesClaimed")
    return 200, {"username": name}


def profile(event):
    me = user_id(event)
    name = _path(event, "username")
    owner = social.username_owner(name)
    if not owner:
        raise ApiError(404, "No user with that name.")
    info = social.public_user(owner)
    recipes = [_card(r, info["username"]) for r in social.recipes_by(owner, 30)]
    return 200, {**info, "user_id": None, "is_me": owner == me,
                 "i_follow": owner != me and social.is_following(me, owner), "recipes": recipes}


def follow(event, on: bool):
    me = user_id(event)
    owner = social.username_owner(_path(event, "username"))
    if not owner:
        raise ApiError(404, "No user with that name.")
    try:
        (social.follow if on else social.unfollow)(me, owner)
    except ValueError as err:
        raise ApiError(400, str(err)) from err
    except social.Conflict:
        pass  # already following / not following: same end state (idempotent)
    metric("Follows" if on else "Unfollows")
    info = social.public_user(owner)
    return 200, {"username": info["username"], "followers": info["followers"], "i_follow": on}


def feed(event):
    me = user_id(event)
    items = social.feed(me)
    names: dict = {}
    for r in items:
        if r["author"] not in names:
            names[r["author"]] = social.public_user(r["author"])["username"]
    return 200, {"recipes": [_card(r, names[r["author"]]) for r in items],
                 "following": social.public_user(me)["following"]}


@api_handler
def handler(event, _context):
    route = event.get("routeKey", "")
    if route == "GET /usernames/{username}":
        return username_available(event)
    if route == "PUT /profile/username":
        return claim(event)
    if route == "GET /users/{username}":
        return profile(event)
    if route == "POST /users/{username}/follow":
        return follow(event, True)
    if route == "DELETE /users/{username}/follow":
        return follow(event, False)
    if route == "GET /feed":
        return feed(event)
    raise ApiError(404, "Unknown route")
