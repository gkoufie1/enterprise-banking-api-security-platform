"""Static regression checks complement provider validation and the AWS smoke run."""

import re
from pathlib import Path


def source(name):
    return re.sub(r"\s+", "", Path(f"infra/{name}.tf").read_text())


def test_scoped_routes_and_model():
    api = source("api")
    for rule in [
        'authorization="COGNITO_USER_POOLS"',
        "authorization_scopes=[each.value.scope]",
        'scope="bank/balances"',
        'scope="bank/statements"',
        "validate_request_body=true",
        '"$default"=aws_api_gateway_model.statement.name',
        "throttling_rate_limit=5",
        "throttling_burst_limit=10",
    ]:
        assert rule in api


def test_edge_and_alerts():
    controls = source("defense")
    for rule in [
        "resource_arn=aws_api_gateway_stage.dev.arn",
        "AWSManagedRulesCommonRuleSet",
        'aggregate_key_type="IP"',
        "alarm_actions=[aws_sns_topic.alerts.arn]",
        "sampled_requests_enabled=false",
    ]:
        assert rule in controls


def test_login():
    main = source("main")
    assert 'allowed_oauth_flows=["code"]' in main
    assert "allow_admin_create_user_only=true" in main
    assert "generate_secret=false" in main


def test_runtime_privilege():
    api = source("api")
    assert '"dynamodb:GetItem","dynamodb:UpdateItem"' in api
    assert '"dynamodb:*"' not in api and '"dynamodb:Scan"' not in api
