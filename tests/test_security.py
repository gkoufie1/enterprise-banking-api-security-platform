import importlib
import json
from pathlib import Path

import boto3
import jsonschema
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

SCHEMA = json.loads(Path("app/statement.json").read_text())


@pytest.fixture
def api(monkeypatch):
    for k, v in {
        "AWS_DEFAULT_REGION": "us-east-1",
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "CLIENT_ID": "client",
        "ISSUER": "pool",
        "TABLE": "demo",
    }.items():
        monkeypatch.setenv(k, v)
    with mock_aws():
        import app.handler as api

        importlib.reload(api)
        db = boto3.resource("dynamodb")
        db.create_table(
            TableName="demo",
            BillingMode="PAY_PER_REQUEST",
            KeySchema=[
                {"AttributeName": "pk", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": k, "AttributeType": "S"} for k in ["pk", "sk"]
            ],
        )
        for name, account in [("alice", "ACC-1001"), ("bob", "ACC-2002")]:
            api.TABLE.put_item(
                Item={
                    "pk": "USER#" + name,
                    "sk": account,
                    "balance": 12345,
                    "entries": [{"age": 1, "amount": 100}, {"age": 40, "amount": 200}],
                }
            )
        monkeypatch.setattr(
            api, "time", type("Clock", (), {"time": lambda: 1800000000})
        )
        yield api


def request(account="ACC-1001", method="GET", **claims):
    auth = {
        "sub": "alice",
        "client_id": "client",
        "iss": "pool",
        "token_use": "access",
        "exp": "1800000600",
        "scope": "openid bank/balances bank/statements",
    }
    auth.update(claims)
    return {
        "requestContext": {"authorizer": {"claims": auth}},
        "resource": "/accounts/{id}" if method == "GET" else "/statements",
        "httpMethod": method,
        "pathParameters": {"id": account},
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps({"accountId": account, "days": 30}),
    }


@pytest.mark.parametrize(
    "claim",
    [
        {"sub": ""},
        {"token_use": "id"},
        {"iss": "other"},
        {"client_id": "wrong"},
        {"exp": "1800000000"},
        {"exp": "Fri Jan 15 08:00:00 UTC 2027"},
        {"exp": "not a date"},
        {"exp": None},
    ],
)
def test_context_rejected(api, claim):
    assert api.handler(request(**claim), None)["statusCode"] == 401


def test_gateway_date_expiry_accepted(api):
    """API Gateway sends exp as a date string. The fixture clock is 08:00:00 UTC."""
    event = request(exp="Fri Jan 15 08:10:00 UTC 2027")
    assert api.handler(event, None)["statusCode"] == 200


def test_no_context(api):
    assert api.handler({}, None)["statusCode"] == 401


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
def test_scope(api, method):
    assert (
        api.handler(request(method=method, scope="openid bank/balances.extra"), None)[
            "statusCode"
        ]
        == 403
    )


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_object_boundary(api, method):
    other = api.handler(request("ACC-2002", method), None)
    missing = api.handler(request("ACC-9999", method), None)
    assert other == missing and other["statusCode"] == 404
    good = api.handler(request("ACC-2002", method, sub="bob"), None)
    assert good["statusCode"] == 200 and good["headers"]["Cache-Control"] == "no-store"
    body = json.loads(good["body"])
    assert "pk" not in body
    if method == "POST":
        assert body["entries"] == [{"ageDays": 1, "amountCents": 100}]
    else:
        assert body["balanceCents"] == 12345


@pytest.mark.parametrize(
    "change",
    [
        {"days": True},
        {"days": 0},
        {"days": 91},
        {"days": "1"},
        {"owner": "bob"},
        {"accountId": "bad"},
        {"days": 1.5},
    ],
)
def test_contract(api, change):
    event = request(method="POST")
    body = json.loads(event["body"]) | change
    assert not jsonschema.Draft4Validator(SCHEMA).is_valid(body)
    event["body"] = json.dumps(body)
    assert api.handler(event, None)["statusCode"] == 400


@pytest.mark.parametrize(
    "body", ["{", "[]", '{"accountId":"ACC-1001","days":1,"days":2}', " " * 1025]
)
def test_malformed(api, body):
    assert (
        api.handler(request(method="POST") | {"body": body}, None)["statusCode"] == 400
    )


def test_content_type(api):
    assert (
        api.handler(request(method="POST") | {"headers": {}}, None)["statusCode"] == 400
    )


def test_anomaly_and_redaction(api, capsys):
    for _ in range(4):
        api.handler(request("ACC-2002"), None)
    logs = capsys.readouterr().out
    assert logs.count('"Anomaly"') == 1
    assert all(s not in logs for s in ["alice", "ACC-2002", "12345", "bank/balances"])


def test_volume_isolation_and_reset(api, monkeypatch):
    for _ in range(30):
        assert api.handler(request(), None)["statusCode"] == 200
    assert api.handler(request(), None)["statusCode"] == 429
    assert api.handler(request("ACC-2002", sub="bob"), None)["statusCode"] == 200
    monkeypatch.setattr(api.time, "time", lambda: 1800000060)
    assert api.handler(request(), None)["statusCode"] == 200


def test_dependency_failure(api, monkeypatch):
    def fail(**kwargs):
        raise ClientError({"Error": {"Code": "InternalServerError"}}, "GetItem")

    monkeypatch.setattr(api.TABLE, "get_item", fail)
    assert api.handler(request(), None)["statusCode"] == 503
