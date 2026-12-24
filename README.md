# Enterprise Banking API Security Platform

**George Koufie · Epixdevo reference implementation**

Designed around production banking API controls: per-customer data isolation, scoped OAuth access, layered rate limiting and anomaly alerting. Tested with seeded test accounts.

Can a customer with a valid access token see another customer's balance? Here Alice can read her own account. Bob's account and a nonexistent account both return the same 404. The third unsuccessful lookup by one identity in a fixed UTC minute emits an anomaly event. Access is denied from the first miss.

![Deployment design](docs/architecture.png)

## Start locally • no AWS account required

Extract the archive. Open a terminal in the directory containing this README. Use Python 3.12. In Windows PowerShell run the following.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest -v -k "object_boundary or anomaly"
```

On Linux or macOS use these commands.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
ruff check app scripts tests
```

[Verification record](docs/verification.md) · [AWS walkthrough](docs/deploy.md) · [Threat model](docs/threats.md) · [Incident runbooks](docs/incidents.md)

## Two read-only operations

| Method and path | OAuth access scope | Input | Success |
|---|---|---|---|
| GET /accounts/{id} | bank/balances | ACC-1001 | 200 with USD balance in integer cents |
| POST /statements | bank/statements | {"accountId":"ACC-1001","days":30} | 200 with entries aged 0 through 29 days |

Statements are seeded test snapshots. POST performs a filtered read. There are no payments, deposits or real customer records. Balances are independent fixtures. The script seeds Alice with ACC-1001 and Bob with ACC-2002.

![Object authorization decision](docs/decision.png)

## Where to look

| File | Design decision |
|---|---|
| scripts/smoke.py | Browser sign-in with OAuth code, S256 PKCE, state and OIDC nonce. Validates ID token with issuer keys. Sends access token for API calls except the deliberate ID-token rejection test. |
| infra/main.tf | Admin-only Cognito sign-up, public app client, ten-minute access tokens, DynamoDB and TTL |
| infra/api.tf | Regional REST API, authorizer per method, JSON model, 5 requests/sec and burst 10 per method, Lambda invoke restrictions |
| infra/defense.tf | AWS common managed rules and IP rate rule at 300 requests per five minutes. Dashboard, four metric filters, three alarms and optional SNS email |
| app/handler.py | Accepts only trusted gateway claims. Enforces client, token use, expiry and exact route scope. Never accepts caller-supplied owner IDs. |
| tests/ | Moto application tests and static regression checks |
| .github/workflows/security.yml | Lint, tests, Terraform format and validation on push, pull request and manual runs. No AWS credentials or deployment. |

Gateway and WAF limits are approximate. Lambda increments a DynamoDB counter and rejects validly formed requests above 30 per subject per fixed minute across both routes. Counter keys rotate every minute. TTL eventually removes old keys. The denial detector counts misses, including repeats, rather than distinct accounts. It can miss slow activity and activity split across windows. It has no learned baseline.

**Evidence boundary.** This is an implementation for an isolated non-production account. See verification before claiming deployment or operational effectiveness. This project has no affiliation with a bank and makes no compliance claim.
