"""Local interactive Cognito client. Never print credentials or callback URLs."""

import argparse
import base64
import getpass
import hashlib
import hmac
import json
import secrets
import subprocess
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import boto3
import jwt
import requests


def seed(cfg):
    idp = boto3.client("cognito-idp", region_name=cfg["region"])
    table = boto3.resource("dynamodb", region_name=cfg["region"]).Table(cfg["table"])
    for name, account, balance in [
        ("alice", "ACC-1001", 251000),
        ("bob", "ACC-2002", 78300),
    ]:
        key = {"UserPoolId": cfg["pool"], "Username": name}
        try:
            user = idp.admin_get_user(**key)
        except idp.exceptions.UserNotFoundException:
            idp.admin_create_user(**key, MessageAction="SUPPRESS")
            user = idp.admin_get_user(**key)
        if user["UserStatus"] == "FORCE_CHANGE_PASSWORD":
            password = getpass.getpass(
                f"New unique test password for {name} (16+ mixed case, symbol, digit): "
            )
            idp.admin_set_user_password(**key, Password=password, Permanent=True)
        sub = next(a["Value"] for a in user["UserAttributes"] if a["Name"] == "sub")
        table.put_item(
            Item={
                "pk": "USER#" + sub,
                "sk": account,
                "balance": balance,
                "entries": [{"age": 1, "amount": -1500}, {"age": 38, "amount": 9000}],
            }
        )
        print(name, account, "ready")


def login(cfg):
    verifier = secrets.token_urlsafe(48)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    codes = []

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            u = urlsplit(self.path)
            q = parse_qs(u.query)
            if (
                u.path != "/callback"
                or self.headers.get("Host") != "localhost:8765"
                or not hmac.compare_digest(
                    q.get("state", [""])[0].encode(), state.encode()
                )
                or not q.get("code")
            ):
                self.send_error(400)
                return
            codes.append(q["code"][0])
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(b"Return to your terminal. Close this tab.")

    common = {"client_id": cfg["client"], "redirect_uri": cfg["callback"]}
    args = common | {
        "response_type": "code",
        "code_challenge_method": "S256",
        "code_challenge": challenge,
        "state": state,
        "nonce": nonce,
        "scope": "openid bank/balances bank/statements",
    }
    with HTTPServer(("127.0.0.1", 8765), Callback) as server:
        server.timeout = 2
        print("Sign in as alice in the local browser. Do not share the redirect.")
        if not webbrowser.open(cfg["domain"] + "/oauth2/authorize?" + urlencode(args)):
            raise SystemExit("Local desktop browser required")
        deadline = time.monotonic() + 180
        while not codes and time.monotonic() < deadline:
            server.handle_request()
    if not codes:
        raise SystemExit("Sign-in timed out")
    response = requests.post(
        cfg["domain"] + "/oauth2/token",
        data=common
        | {
            "grant_type": "authorization_code",
            "code": codes[0],
            "code_verifier": verifier,
        },
        timeout=15,
        allow_redirects=False,
    )
    response.raise_for_status()
    tokens = response.json()
    raw = tokens["id_token"]
    key = jwt.PyJWKClient(
        cfg["issuer"] + "/.well-known/jwks.json"
    ).get_signing_key_from_jwt(raw)
    claims = jwt.decode(
        raw,
        key.key,
        algorithms=["RS256"],
        issuer=cfg["issuer"],
        audience=cfg["client"],
        options={"require": ["exp", "iat", "sub", "nonce"]},
    )
    if (
        claims.get("token_use") != "id"
        or claims["nonce"] != nonce
        or claims.get("cognito:username") != "alice"
    ):
        raise SystemExit(
            "Expected alice and a valid ID token. Check your browser session."
        )
    return tokens


def smoke(cfg):
    tokens = login(cfg)

    def check(path, status, token=None, payload=None):
        headers = {"User-Agent": "BankApiSmoke/1.0"}
        if token:
            headers["Authorization"] = "Bearer " + token
        r = requests.request(
            "POST" if payload is not None else "GET",
            cfg["api"] + path,
            json=payload,
            headers=headers,
            timeout=15,
            allow_redirects=False,
        )
        print(path, r.status_code)
        if r.status_code not in status:
            raise SystemExit(
                f"Expected {status}. Stop and inspect gateway and Lambda metrics."
            )

    own = "/accounts/ACC-1001"
    access = tokens["access_token"]
    check(own, [401])
    check(own, [401, 403], tokens["id_token"])
    check(own, [200], access)
    check("/statements", [400], access, {"accountId": "ACC-1001", "days": 91})
    check("/statements", [200], access, {"accountId": "ACC-1001", "days": 30})
    if time.time() % 60 > 50:
        time.sleep(61 - time.time() % 60)
    for _ in range(3):
        check("/accounts/ACC-2002", [404], access)
    print("Verify Anomaly in CloudWatch. This script does not verify alarm delivery.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["seed", "smoke"])
    args = parser.parse_args()
    config = json.loads(
        subprocess.check_output(
            ["terraform", "-chdir=infra", "output", "-json", "demo"]
        )
    )
    (seed if args.action == "seed" else smoke)(config)
