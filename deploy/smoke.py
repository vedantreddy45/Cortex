"""Verify a LOCAL Compose stack with two short-lived random test accounts."""

import http.cookiejar
import json
import os
import secrets
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request


def compose(*args, stdin=None):
    return subprocess.run(
        ["docker", "compose", *args],
        input=stdin,
        text=True,
        check=True,
        capture_output=True,
    ).stdout


def manage(name, action, secret):
    # The disposable secret travels over stdin, never in argv, files or logs.
    compose(
        "exec",
        "-T",
        "api",
        "python",
        "-c",
        "import sys; from cortex.accounts import Accounts; from cortex.storage import configured; Accounts(configured('unused')).manage(sys.argv[1],sys.argv[2],sys.stdin.read())",
        name,
        action,
        stdin=secret,
    )


class Session:
    def __init__(self, ctx):
        self.client = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=ctx),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        )

    def request(self, path, body=None, method=None):
        req = urllib.request.Request(
            "https://localhost:" + os.getenv("CORTEX_HTTPS_PORT", "18443") + path,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json", "X-Cortex-Client": "web"},
        )
        with self.client.open(req, timeout=8) as response:
            return json.load(response)


def main():
    # Only use the public CA certificate from the local, developer-owned stack.
    cert = compose(
        "exec", "-T", "edge", "cat", "/data/caddy/pki/authorities/local/root.crt"
    )
    ctx = ssl.create_default_context(cadata=cert)
    a, b = Session(ctx), Session(ctx)
    created = []
    try:
        for client in (a, b):
            name = "smoke_" + secrets.token_hex(8)
            secret = secrets.token_urlsafe(32)
            manage(name, "create", secret)
            credentials = {"name": name, "password": secret}
            created.append(credentials)
            assert client.request("/auth/login", credentials)["name"] == name
        path = "/v1/practice/"
        temp = path + "short-term/day"
        assert a.request(temp, {"text": "Pack lunch"})["notes"] == ["Pack lunch"]
        assert not b.request(temp)["notes"]
        assert not a.request(path + "memories")
        assert not a.request(temp, method="DELETE")["notes"]
        note = a.request(
            path + "memories", {"text": "I am building Cortex using Python."}
        )
        assert len(a.request(path + "graph")["edges"]) == 2
        assert not b.request(path + "graph")["edges"]
        assert not b.request(path + "memories")
        # Exercise both lazy models and the account boundary in the actual image.
        assert a.request(path + "digest", {})["total"] == 1
        assert b.request(path + "digest", {})["total"] == 0
        assert (
            a.request(
                path + "trace", {"start": "You", "relations": ["builds", "uses"]}
            )["paths"][0]["answer"]
            == "Python"
        )
        assert (
            a.request(path + "search", {"query": "Cortex", "mode": "advanced"})[0]["id"]
            == note["id"]
        )
        assert a.request(
            path + "preview",
            {
                "method": "flan",
                "messages": [{"role": "user", "content": "I live in Mumbai."}],
            },
        )[0]["advice"]
        # An automatic change must preserve the ID and remain invisible to b.
        observed = a.request(
            path + "observe",
            {
                "messages": [{"role": "user", "content": "I live in Pune."}],
                "event_id": "turn-1",
            },
        )
        mid = observed["decisions"][0]["id"]
        update = {
            "messages": [{"role": "user", "content": "I moved to Mumbai."}],
            "event_id": "turn-2",
        }
        assert a.request(path + "observe", update)["decisions"][0]["version"] == 2
        assert a.request(path + "observe", update)["replayed"]
        assert b.request(path + "memories/" + mid + "/history") == []
        assert (
            a.request(
                path + "memories/" + mid + "?expected_version=2", method="DELETE"
            )["versions_deleted"]
            == 2
        )
        if "--restart" in sys.argv:
            # Only do this on an isolated installation. All sessions will end.
            compose("restart", "api")
            for _ in range(40):
                try:
                    if a.request("/v1/health")["ready"]:
                        break
                except urllib.error.URLError:
                    time.sleep(0.5)
            assert a.request("/auth/me")["name"] is None
            a.request("/auth/login", created[0])
            assert a.request(path + "memories")[0]["id"] == note["id"]
        assert (
            a.request(path + "memories/" + note["id"], method="DELETE")[
                "versions_deleted"
            ]
            == 1
        )
        assert a.request("/auth/logout", {})["signed_out"]
        print("HTTPS, authentication, storage and graph isolation passed.")
    finally:
        for credentials in created:
            manage(credentials["name"], "disable", "")


if __name__ == "__main__":
    main()
