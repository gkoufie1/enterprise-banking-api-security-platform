# Threat model and trust boundaries

Assets include test balances, statements, tokens, user identities, logs and deployment state. Protect confidentiality across customers, integrity of access decisions and service availability. The only browser redirect is a local development callback. No untrusted caller should have direct Lambda invoke or DynamoDB credentials.

| Boundary and failure | Control and evidence | Remaining risk |
|---|---|---|
| Browser to Cognito • code interception or response substitution | S256 PKCE, state and nonce, issuer and audience validation in smoke.py | Workstation compromise, session reuse. Close the browser session. |
| Caller to API • token misuse | Cognito authorizer with method scopes plus Lambda client and expiry checks | Local tests inject validated context. Live token verification requires AWS. Short-lived bearer tokens can be replayed. |
| Gateway to Lambda • forged context | Invoke permission scoped to dev-stage method and path | An IAM principal with direct invocation could fabricate claims. Restrict IAM outside this stack. |
| Lambda to data • OWASP API1 object authorization | Trusted subject selects partition. Missing and foreign IDs share response. See test_object_boundary. | Joint accounts and delegation require explicit entitlements. A compromised function role can access other partitions. |
| Request and response • API3 property authorization | Reject extra fields and duplicate keys, allowlist returned fields | Future fields need explicit sensitivity review. |
| Public endpoint • API4 consumption | WAF, stage limits, per-subject atomic counters, bounded input | Shared IPs can cause false positives. Requests still cost money. |
| Customer operations • API5 function authorization | Different read scopes and deny unknown routes | Both scopes are available to all test customers. No administrator operations. |
| Logs and metrics • disclosure or missed investigation | Pseudonymous actor, no payload logs, no WAF samples, seven-day Lambda retention | Hashes are linkable. No durable success audit, separate SIEM, or principal mapping service. |
| CI and operator • tampering | Read-only workflow token, no deploy job, provider lock file | Enforce branch review and pin Actions to reviewed commits before shared use. |

Production review would also require MFA, centralized immutable auditing, high availability exercises, permissions reviews, secure state, incident ownership, load tests and independent control verification. No assertion of PCI or banking compliance.

References: [OWASP API risks](https://owasp.org/API-Security/editions/2023/en/0x11-t10/), [Cognito authorizers](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html), [AWS authorization endpoint](https://docs.aws.amazon.com/cognito/latest/developerguide/authorization-endpoint.html).
