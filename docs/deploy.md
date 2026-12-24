# AWS deployment walkthrough

Use the local tests first. A live deployment creates a public regional endpoint and billable resources. WAF has standing charges plus usage. CloudWatch, API Gateway, Cognito, SNS, DynamoDB and Lambda can also incur costs. Rate rules are not budget caps. Use a disposable US commercial AWS sandbox with a budget alert. Review [WAF pricing](https://aws.amazon.com/waf/pricing/). Keep the environment short-lived. Never use a production account.

## Prepare

Install AWS CLI v2, Terraform 1.11.4 and the README Python environment. Use a local desktop browser and activate the environment. On PowerShell, if activation is unavailable, substitute .\.venv\Scripts\python.exe for python. Authenticate with short-lived AWS credentials. Verify account and region before proceeding. The default is us-east-1. Use one copy per account and region. Terraform uses local state. Keep it encrypted on disk, outside Git and cloud sync. Never share plan files. For a team use a protected remote backend with locking.

```bash
aws sts get-caller-identity
terraform -chdir=infra init
terraform -chdir=infra validate
terraform -chdir=infra plan -out=dev.tfplan
```

Review creations, IAM scope, API authorization and WAF association. Stop if any unexpected changes appear. For email alerts set TF_VAR_alert_email before planning and confirm the SNS subscription after apply. Without it alerts remain visible in CloudWatch and publish to an unsubscribed topic.

## Deploy and check

```bash
terraform -chdir=infra apply dev.tfplan
python scripts/smoke.py seed
python scripts/smoke.py smoke
```

Seed creates two test users. Set unique test-only passwords interactively. A rerun replaces their demo rows. Smoke opens the Cognito hosted sign-in on your workstation. Sign in as alice. The callback listens on loopback port 8765 for three minutes. Keep the terminal private. The app never needs an AWS key in the browser.

| Scenario | Expected result |
|---|---|
| No Authorization header | 401 |
| ID token submitted to scoped route | 401 or 403 |
| Alice balance and 30-day statement | 200 for each |
| 91-day statement | 400 |
| Three Bob account reads as Alice | Three identical 404 responses |

Confirm the regional web ACL is associated to the dev stage in WAF, and the managed and IP rules are active. Check the five-minute WAF metric period as needed. In CloudWatch open the bankapi dashboard and the Anomaly alarm. Allow several minutes. Inspect the Lambda log group with Logs Insights.

```
fields @timestamp, event, actor, attempts, request
| filter event in ["Denied","Anomaly","Throttled","StoreFailure"]
| sort @timestamp desc
| limit 50
```

Record UTC time, commit, outcomes and redacted metric screenshots. Check alarm history and delivery separately. Two smoke runs within one minute may produce only one anomaly. Never publish tokens, passwords, callbacks, account IDs, raw state or subscriber information.

## Troubleshooting and rollback

- A new Cognito domain or WAF association can take time to propagate. Verify region, pool and exact callback. If association failed, keep the pool empty, re-plan and review the remaining changes before applying.
- For an unexpected 403, compare the WAF block count with API errors and review scopes. For 5xx check Lambda Errors and StoreFailure. Avoid printing tokens.
- To roll back code, check out the last reviewed revision using the same private state. Review a fresh plan before applying. Stop if pool or table replacement is proposed.
- To remove the entire disposable environment, verify account identity again. The following destroys users, data and logs. Save sanitized evidence first.

```bash
aws sts get-caller-identity
terraform -chdir=infra plan -destroy
terraform -chdir=infra destroy
terraform -chdir=infra state list
```

Check WAF, API Gateway, Cognito, CloudWatch and DynamoDB in the chosen region for leftovers. Retain state securely until removal is verified.
