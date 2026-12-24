# Enterprise Banking API Security Platform

**George Koufie · Epixdevo reference implementation**

Designed around production banking API controls: per-customer data isolation, scoped OAuth access, layered rate limiting and anomaly alerting. Tested with seeded test accounts.

## The short version

Alice and Bob both bank online. Alice signs in properly, gets a valid access token, then changes the account number in her request from hers to Bob's. What should happen?

She should get nothing. She shouldn't even learn that Bob's account exists.

Many APIs get this wrong. They check that you are signed in and forget to check that the record is yours. OWASP ranks this first on its list of API security risks, under the name Broken Object Level Authorization. I built this API to close that gap, then added the layers a bank would expect around it.

![How a request travels through the system](docs/architecture.png)

## What happens to a request

1. **AWS WAF** sees it first. It blocks common attack patterns and slows down any single IP address sending too much traffic.
2. **API Gateway** checks the access token, confirms it allows this particular action, and rejects badly formed statement requests.
3. **Lambda** runs my Python code. It checks the token details again, counts the request against the customer's limit, and looks up the account.
4. **DynamoDB** returns a record only if it is stored under that customer's own ID.
5. **CloudWatch** records refusals and failures, and raises an alarm when something looks wrong.

There are two operations, and both only read data.

| Request | What it returns | Permission needed |
|---|---|---|
| `GET /accounts/{id}` | The balance, in cents | `bank/balances` |
| `POST /statements` | Transactions from the last 1 to 90 days | `bank/statements` |

## Problems and how I solved them

### 1. A signed-in customer could ask for someone else's account

The API never lets the caller say who they are. My code takes the customer ID from the verified token and uses it as the first half of the database key. Alice's request can only search Alice's records, so there is no ownership check for a developer to forget later.

### 2. Error messages can give away which accounts exist

If Bob's account said "forbidden" and a made-up account said "not found", an attacker could work out which numbers are real. Both return exactly the same 404 here, and a test compares the two responses to keep it that way.

![How the API decides whether to return a balance](docs/decision.png)

### 3. A valid token can still be the wrong token

Signing in produces an ID token, which says who you are, and an access token, which says what you may do. Only the second belongs in an API call. Lambda checks the token's type, issuer, app and expiry, plus the permission for that route. Access tokens last ten minutes, which limits the damage if one leaks.

### 4. The expiry check would have locked everyone out

This one was a bug in my own code. The expiry check expected a number, and my tests supplied a number, so everything passed. Then a review of the published examples showed that API Gateway hands Lambda a date written out as text, like `Tue Oct 25 10:11:58 UTC 2022`. With that format, the old code refused a perfectly good token.

The code now reads both formats and treats anything it can't understand as expired. I added tests for a valid date, an expired date, nonsense and a missing value. The lesson stuck with me: a test is only as good as the input you copy into it.

### 5. One rate limit isn't enough

An IP limit doesn't stop one customer using many addresses. A customer limit doesn't protect the front door. So there are three:

| Where | Limit | What it is for |
|---|---|---|
| WAF | 300 requests per 5 minutes per IP address | Floods from one place |
| API Gateway | 5 per second per operation, with bursts of 10 | Protecting the service as a whole |
| Lambda and DynamoDB | 30 per minute per customer | One account being overused |

The first two are approximate by design. The third is an exact counter.

### 6. Blocking an attack quietly isn't much help

Someone should know it happened. The third failed lookup by one customer within a minute sends an anomaly event, which triggers a CloudWatch alarm. Logs hold a scrambled customer ID and never the token, balance or account number, so the logs don't become a second place to steal data from.

## Tools I used and why

| Tool | What it does here | Why I chose it |
|---|---|---|
| **Amazon Cognito** | Signs customers in and issues tokens | Avoids writing my own password handling |
| **AWS WAF** | Filters traffic before it reaches the API | Stops common attacks without running any of my code |
| **API Gateway** | Front door: tokens, permissions, input checks, speed limits | Turns away bad requests before Lambda runs |
| **AWS Lambda** (Python 3.12) | Runs the security and account logic | No servers to patch, and no compute charge when idle |
| **DynamoDB** | Stores accounts and request counters | Its key design makes per-customer separation natural |
| **CloudWatch and SNS** | Logs, dashboard, alarms and optional email | Turns refusals into something a person can act on |
| **Terraform** | Describes all the AWS resources as code | The setup can be reviewed, repeated and removed cleanly |
| **pytest and Moto** | Tests the code against a simulated AWS | Fast, free, and needs no AWS account |
| **Ruff and GitHub Actions** | Check style, tests and Terraform on every push | Catches mistakes before they reach AWS |

The sign-in script uses OAuth 2.0 with PKCE. In plain terms, a stolen sign-in code is useless without a one-time secret that never leaves the computer that started the sign-in.

## Try it on your computer

You need Python 3.12. You don't need an AWS account.

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Linux or macOS:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
```

To run it on AWS, follow the [deployment guide](docs/deploy.md). It creates resources that cost money, so read the cost notes first.

## Where things are

| Path | Contents |
|---|---|
| [app/handler.py](app/handler.py) | The API logic and security checks |
| [infra/](infra/) | Terraform for all the AWS resources |
| [scripts/smoke.py](scripts/smoke.py) | Creates the test accounts and checks a live deployment |
| [tests/](tests/) | 34 automated tests |
| [docs/threats.md](docs/threats.md) | What could go wrong and what covers it |
| [docs/incidents.md](docs/incidents.md) | What to do when an alarm goes off |
| [docs/verification.md](docs/verification.md) | What has been tested, and what hasn't |

## What it doesn't do yet

- The live AWS test is still pending. The code passes its automated tests and the Terraform is valid, but I haven't recorded a deployment yet.
- Sign-in has no multi-factor authentication. A real bank would need it.
- Accounts have one owner. Joint accounts would need their own permission records.
- The alarm can miss a patient attacker who spreads attempts over several minutes.
- Successful reads aren't logged, so there is no full audit trail.

All accounts in this repository are test accounts. There are no real customer records, it isn't connected to a bank, and I make no compliance claim.
