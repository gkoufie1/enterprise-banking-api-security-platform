# Security incident runbooks

Record start time in UTC, owner, severity, deployment version, affected route, aggregate count and redacted request IDs. Preserve evidence before changing controls. Never copy authorization headers or sensitive payloads to tickets. Coordinate any action with the system owner. These procedures apply to the isolated dev environment.

## A • Repeated account denials or suspected disclosure

1. Check Anomaly, Denied and the Logs Insights query in deploy.md. Correlate pseudonymous actor and timestamps. Rule out the scheduled demo. Three denials alone do not prove data exposure.
2. If a foreign record returned 200, treat as critical. Restrict the affected route at WAF immediately, preserve logs and notify the designated incident lead. Verify the restriction. Existing logs alone cannot establish which successful reads occurred.
3. Review subject extraction, Lambda invoke permissions and partition keys. Revert the offending deployment. Restore only after positive and negative tests on both routes pass.
4. Remove the temporary restriction with approval, monitor the next two windows and document scope, unknowns and follow-up actions.

## B • Suspected token disclosure or wrong token accepted

1. Stop the demo, restrict the affected route and identify the pool, client and issue time without logging the token.
2. Disable the affected test identity and revoke its sessions. Assume issued tokens may continue to validate until expiry. Keep restrictions until expiry or explicit denial is confirmed.
3. Review issuer, client, token use and scopes. Correct policy via Terraform. Recheck that anonymous and ID-token calls fail while authorized calls succeed.
4. Re-enable only the verified identity. Confirm no credentials were retained in logs or source history.

## C • WAF false positive, unusual traffic or service failure

1. Compare WAF blocks, REST 4xx/5xx, Throttled, StoreFailure and Lambda Errors. Check recent policy changes. A WAF block may never reach Lambda.
2. For sustained load, limit the affected route and check spend. For availability failures, verify table access and runtime IAM. Maintain fail-closed authorization.
3. If a rule breaks legitimate requests, test a narrow scoped change in isolation. Avoid turning off the entire ACL. Review the plan and establish a rollback commit.
4. Verify a valid balance, an invalid statement and a foreign account denial. Restore previous rules if security regresses. Record resolution and alert tuning decisions.
