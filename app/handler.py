"""REST proxy. Trust only the Cognito authorizer context of the permitted stage."""

import hashlib
import json
import os
import re
import time
from datetime import UTC, datetime

import boto3
from botocore.exceptions import ClientError

TABLE = boto3.resource("dynamodb").Table(os.environ["TABLE"])
ROUTES = {
    ("GET", "/accounts/{id}"): "bank/balances",
    ("POST", "/statements"): "bank/statements",
}


def reply(code, payload):
    return {
        "statusCode": code,
        "body": json.dumps(payload),
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
    }


def audit(event, actor, **fields):
    print(json.dumps({"event": event, "actor": actor, **fields}))


def count(pk, kind, now):
    result = TABLE.update_item(
        Key={"pk": pk, "sk": f"{kind}#{now // 60}"},
        UpdateExpression="SET expires = :ttl ADD #n :one",
        ExpressionAttributeNames={"#n": "hits"},
        ExpressionAttributeValues={":ttl": now + 3600, ":one": 1},
        ReturnValues="UPDATED_NEW",
    )
    return int(result["Attributes"]["hits"])


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def expiry(value):
    """Return epoch seconds, or 0 (already expired) if the claim is unusable.

    REST API Cognito authorizers pass exp as "Tue Oct 25 10:11:58 UTC 2022".
    """
    text = str(value)
    if re.fullmatch("[0-9]{1,12}", text):
        return int(text)
    try:
        parsed = datetime.strptime(text, "%a %b %d %H:%M:%S UTC %Y")
    except ValueError:
        return 0
    return int(parsed.replace(tzinfo=UTC).timestamp())


def parse(event, method):
    if method == "GET":
        account = (event.get("pathParameters") or {}).get("id")
        days = None
    else:
        headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
        if (
            headers.get("content-type", "").split(";")[0].strip().lower()
            != "application/json"
        ):
            raise ValueError
        raw = event.get("body") or ""
        if event.get("isBase64Encoded") or len(raw.encode()) > 1024:
            raise ValueError
        data = json.loads(raw, object_pairs_hook=unique)
        if not isinstance(data, dict) or set(data) != {"accountId", "days"}:
            raise ValueError
        account, days = data["accountId"], data["days"]
        if type(days) is not int or not 1 <= days <= 90:
            raise ValueError
    if not isinstance(account, str) or not re.fullmatch("ACC-[0-9]{4}", account):
        raise ValueError
    return account, days


def handler(event, context):
    ctx = event.get("requestContext", {})
    c = ctx.get("authorizer", {}).get("claims", {})
    now = int(time.time())
    if (
        not c.get("sub")
        or c.get("token_use") != "access"
        or c.get("client_id") != os.environ["CLIENT_ID"]
        or c.get("iss") != os.environ["ISSUER"]
        or expiry(c.get("exp")) <= now
    ):
        return reply(401, {"error": "unauthorized"})
    method = event.get("httpMethod")
    scope = ROUTES.get((method, event.get("resource")))
    if not scope or scope not in c.get("scope", "").split():
        return reply(403, {"error": "forbidden"})
    pk = "USER#" + c["sub"]
    actor = hashlib.sha256(pk.encode()).hexdigest()[:20]
    try:
        account, days = parse(event, method)
    except (ValueError, TypeError, RecursionError):
        return reply(400, {"error": "invalid request"})
    try:
        if count(pk, "volume", now) > 30:
            audit("Throttled", actor)
            return reply(429, {"error": "rate limited"})
        # A caller cannot choose the partition. Never scan the full table.
        item = TABLE.get_item(Key={"pk": pk, "sk": account}, ConsistentRead=True).get(
            "Item"
        )
        if not item:
            n = count(pk, "denied", now)
            audit("Denied", actor, request=ctx.get("extendedRequestId"), attempts=n)
            if n == 3:
                audit("Anomaly", actor, reason="three_denied_per_minute")
            return reply(404, {"error": "not found"})
        if days is None:
            return reply(
                200,
                {
                    "accountId": account,
                    "balanceCents": int(item["balance"]),
                    "currency": "USD",
                },
            )
        rows = [
            {"ageDays": int(row["age"]), "amountCents": int(row["amount"])}
            for row in item["entries"]
            if 0 <= row["age"] < days
        ]
        return reply(200, {"accountId": account, "days": days, "entries": rows})
    except ClientError:
        audit("StoreFailure", actor)
        return reply(503, {"error": "temporarily unavailable"})
