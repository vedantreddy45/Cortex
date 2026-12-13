"""One client owns one authenticated session and one notebook."""

import os
import re
import ssl
from urllib.parse import urlsplit

import httpx


class CortexError(RuntimeError):
    """HTTP status is available to callers. Transport failures have no status."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def note_id(value):
    # Never allow a tool argument to become an arbitrary path or query string.
    if not re.fullmatch(r"[a-f0-9]{32}", value):
        raise ValueError("Expected a Cortex memory ID.")
    return "memories/" + value


def thread_path(thread):
    if not isinstance(thread, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", thread):
        raise ValueError("Expected a short thread name.")
    return "short-term/" + thread


class MemoryClient:
    def __init__(
        self,
        url="http://127.0.0.1:8000",
        *,
        profile="personal",
        key=None,
        api_key=None,
        username=None,
        password=None,
        ca_file=None,
        timeout=20,
    ):
        parsed = urlsplit(url)
        if (
            not parsed.hostname
            or parsed.username is not None
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Provide an origin without credentials, path or query.")
        if parsed.scheme != "https" and not (
            parsed.scheme == "http"
            and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
        ):
            raise ValueError("Use HTTPS outside loopback.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", profile):
            raise ValueError("Invalid profile.")
        if api_key is not None and (
            key
            or username
            or password
            or not re.fullmatch(r"ctx_[A-Za-z0-9_-]{43}", api_key)
        ):
            raise ValueError("Use a single valid developer key.")
        if bool(username) != bool(password) or (username and key):
            raise ValueError(
                "Use either a local key or a complete username/password pair."
            )
        self.profile = profile
        self.origin = url.rstrip("/")
        self._prefix = f"/v1/{profile}/"
        self._account = bool(username)
        headers = {"X-Cortex-Client": "web"}
        if api_key:
            headers["Authorization"] = "Bearer " + api_key
        elif username:
            headers["X-Cortex-Account"] = username
        else:
            headers["X-Cortex-Key"] = key or "local"
        self._http = httpx.Client(
            base_url=url,
            headers=headers,
            timeout=timeout,
            trust_env=False,
            verify=ssl.create_default_context(cafile=ca_file),
            follow_redirects=False,
        )
        if username:
            try:
                self._request(
                    "POST", "/auth/login", json={"name": username, "password": password}
                )
            except Exception:
                self._http.close()
                raise

    @classmethod
    def from_env(cls):
        """Configure once outside the agent. Tool arguments cannot switch users."""
        return cls(
            os.getenv("CORTEX_URL", "http://127.0.0.1:8000"),
            profile=os.getenv("CORTEX_PROFILE", "personal"),
            key=os.getenv("CORTEX_KEY"),
            api_key=os.getenv("CORTEX_API_KEY"),
            username=os.getenv("CORTEX_USERNAME"),
            password=os.getenv("CORTEX_PASSWORD"),
            ca_file=os.getenv("CORTEX_CA_FILE"),
        )

    def _request(self, method, path, **kwargs):
        # Do not blindly retry writes after a timeout. An event_id can be reused
        # for observe() when the original request's outcome is unknown.
        url = path if path.startswith("/") else self._prefix + path
        try:
            response = self._http.request(method, url, **kwargs)
        except httpx.HTTPError:
            raise CortexError(
                "Cannot reach Cortex. Check URL, TLS and service availability."
            ) from None
        if not response.is_success:
            messages = {
                401: "Sign in again or check your credentials.",
                403: "Access denied.",
                404: "Memory or route missing.",
                409: "Version or event conflict. Read history before retrying.",
                422: "Invalid input or conflicting facts.",
                429: "Rate limited. Wait before retrying.",
            }
            raise CortexError(
                messages.get(response.status_code, "Cortex request failed."),
                response.status_code,
            )
        try:
            return response.json()
        except ValueError:
            raise CortexError("Expected a JSON response from Cortex.") from None

    def create_key(self, label, permission="read", days=30):
        """Requires an account session. The server reveals the key once."""
        return self._request(
            "POST",
            "/auth/keys",
            json={
                "profile": self.profile,
                "label": label,
                "permission": permission,
                "days": days,
            },
        )

    def list_keys(self):
        return self._request("GET", "/auth/keys")

    def revoke_key(self, key_id):
        if not re.fullmatch("[a-f0-9]{32}", key_id):
            raise ValueError("Invalid key identifier.")
        return self._request("DELETE", "/auth/keys/" + key_id)

    def sync_status(self):
        """Return aggregate state for the configured local profile only."""
        return self._request("GET", "background")

    def control_sync(self, action):
        """Request a pass, pause at the next item, or resume."""
        if action not in ("now", "pause", "resume"):
            raise ValueError("Choose now, pause or resume.")
        return self._request("POST", "background/" + action)

    def snapshot(self):
        return self._request("GET", "sync")

    def send_change(self, mid, expected_version, text):
        return self._request(
            "POST",
            "sync",
            json={"id": mid, "expected_version": expected_version, "text": text},
        )

    def jot(self, thread, text):
        """Append to a temporary thread without writing to the notebook."""
        return self._request("POST", thread_path(thread), json={"text": text})

    def recent(self, thread):
        return self._request("GET", thread_path(thread))

    def clear_recent(self, thread):
        return self._request("DELETE", thread_path(thread))

    def remember(self, text: str):
        """Explicitly save one reviewed note. For automatic decisions use observe."""
        return self._request("POST", "memories", json={"text": text})

    def observe(self, messages, *, event_id=None, dry_run=False):
        """Send a new user turn or a list of role/content dictionaries."""
        if isinstance(messages, str):
            messages = [{"role": "user", "content": messages}]
        return self._request(
            "POST",
            "observe",
            json={"messages": messages, "event_id": event_id, "dry_run": dry_run},
        )

    def recall(self, query, *, limit=5, minimum=0.25, mode="hybrid", as_of=None):
        return self._request(
            "POST",
            "search",
            json={
                "query": query,
                "limit": limit,
                "minimum": minimum,
                "mode": mode,
                "as_of": as_of,
            },
        )

    def ask(self, query, *, as_of=None):
        return self._request("POST", "ask", json={"query": query, "as_of": as_of})

    def context(self, query, *, budget=128, mode="hybrid"):
        return self._request(
            "POST", "context", json={"query": query, "budget": budget, "mode": mode}
        )

    def synthesis(self):
        return self._request("GET", "synthesis")

    def consolidate(self, offset=0, limit=12):
        return self._request(
            "POST", f"consolidate?offset={int(offset)}&limit={int(limit)}"
        )

    def resolve(self, keep, hide):
        def ref(row):
            return {key: row[key] for key in ("id", "version")}

        return self._request(
            "POST", "resolutions", json={"keep": ref(keep), "hide": ref(hide)}
        )

    def resolutions(self):
        return self._request("GET", "resolutions")

    def undo_resolution(self, token):
        if not re.fullmatch("[a-f0-9]{32}", token):
            raise ValueError("Invalid resolution token.")
        return self._request("DELETE", "resolutions/" + token)

    def journey(self, *, budget=128, as_of=None):
        """Read study history with original version citations."""
        return self._request("POST", "journey", json={"budget": budget, "as_of": as_of})

    def inspect(self, text):
        """Explain a proposed user turn without saving a note or receipt."""
        return self._request(
            "POST", "inspect", json={"messages": [{"role": "user", "content": text}]}
        )

    def digest(self, *, budget=128, as_of=None):
        """Consolidate quotes and keep links to their original versions."""
        return self._request("POST", "digest", json={"budget": budget, "as_of": as_of})

    def trace(self, start, relations, *, as_of=None):
        return self._request(
            "POST",
            "trace",
            json={"start": start, "relations": relations, "as_of": as_of},
        )

    def rate(self, memory_id, priority, *, expected_version):
        return self._request(
            "POST",
            note_id(memory_id) + "/priority",
            json={"priority": priority, "expected_version": expected_version},
        )

    def preview(self, messages, method="flan"):
        if isinstance(messages, str):
            messages = [{"role": "user", "content": messages}]
        return self._request(
            "POST", "preview", json={"messages": messages, "method": method}
        )

    def history(self, memory_id):
        return self._request("GET", note_id(memory_id) + "/history")

    def graph(self, *, as_of=None):
        return self._request("GET", "graph", params={"as_of": as_of} if as_of else {})

    def update(self, memory_id, text, *, expected_version):
        if type(expected_version) is not int or expected_version < 1:
            raise ValueError("Provide the current positive version.")
        return self._request(
            "PATCH",
            note_id(memory_id),
            json={"text": text, "expected_version": expected_version},
        )

    def forget(self, memory_id, *, expected_version):
        """Permanently remove all versions after an explicit decision."""
        if type(expected_version) is not int or expected_version < 1:
            raise ValueError("Provide the current positive version.")
        return self._request(
            "DELETE", note_id(memory_id), params={"expected_version": expected_version}
        )

    def close(self):
        if self._http.is_closed:
            return
        try:
            if self._account:
                self._request("POST", "/auth/logout")
        except CortexError:
            # An expired or unreachable session should not mask an earlier error.
            pass
        finally:
            self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
