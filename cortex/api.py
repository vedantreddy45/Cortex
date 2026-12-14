"""HTTP interface. In shared modes each notebook belongs to a signed-in account."""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from secrets import compare_digest
from time import monotonic
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    HTTPException,
    Request,
    Response,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import consolidation, replication
from .accounts import NAME, TTL, Accounts, Throttled
from .automatic import observe
from .backup import Scheduler
from .classifier import Classifier
from .engine import Memory, StaleVersion
from .graph import graph
from .ingest import ProviderError, classify_unknown, extract
from .intelligence import language_preview
from .journey import journey
from .keys import READ_POSTS, Keys
from .operations import Limiter, Metrics
from .storage import configured
from .temporary import Unavailable, attach

Text = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=800, pattern=r"^[^\x00]+$"
    ),
]
Profile = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,48}$")]


class KeyRequest(BaseModel):
    label: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^\x00]+$"
        ),
    ]
    profile: Profile
    permission: Literal["read", "write"] = "read"
    days: int = Field(default=30, ge=1, le=365, strict=True)


class SyncChange(BaseModel):
    id: str = Field(pattern="^[a-f0-9]{32}$")
    expected_version: int = Field(strict=True, ge=0, le=2147483647)
    text: Text | None  # Required. Explicit null propagates a confirmed deletion.


class Credentials(BaseModel):
    name: str = Field(pattern="^" + NAME + "$")
    password: str = Field(min_length=1, max_length=256)


class Note(BaseModel):
    text: Text


class Edit(Note):
    expected_version: int | None = Field(default=None, ge=1)


class Message(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str = Field(min_length=1, max_length=4000)


class Observation(BaseModel):
    messages: list[Message] = Field(min_length=1, max_length=20)
    event_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_.:-]{1,128}$")
    dry_run: bool = False


class Conversation(BaseModel):
    messages: list[Message] = Field(min_length=1, max_length=20)
    method: Literal["rules", "minilm", "ollama", "flan"] = "rules"


class Fact(Edit):
    turn: int = Field(ge=1, le=20)
    replace_id: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")

    @model_validator(mode="after")
    def check_target(self):
        if (self.replace_id is None) != (self.expected_version is None):
            raise ValueError("A replacement needs both an ID and a version.")
        return self


class Batch(BaseModel):
    facts: list[Fact] = Field(min_length=1, max_length=40)


class Question(BaseModel):
    query: Text
    as_of: AwareDatetime | None = None


SearchMode = Literal["semantic", "keyword", "hybrid", "fusion", "advanced"]


class Rating(BaseModel):
    expected_version: int = Field(ge=1)
    priority: int = Field(strict=True, ge=-1, le=1)


class Reference(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    version: int = Field(strict=True, ge=1)


class Resolution(BaseModel):
    keep: Reference
    hide: Reference


class Digest(BaseModel):
    budget: int = Field(default=128, ge=1, le=4096)
    as_of: AwareDatetime | None = None


class Trace(BaseModel):
    start: Text
    relations: list[Text] = Field(min_length=1, max_length=4)
    as_of: AwareDatetime | None = None


class Query(Question):
    limit: int = Field(default=5, ge=1, le=50)
    minimum: float = Field(default=0.25, ge=0, le=1)
    mode: SearchMode = "hybrid"


class Context(BaseModel):
    mode: SearchMode = "hybrid"
    query: Text
    budget: int = Field(default=128, ge=1, le=4096)


def create_app(
    database="data/cortex.sqlite",
    key=None,
    model=None,
    mode="local",
    host=None,
    redis_url=None,
    background=None,
    rpm=240,
    metrics_enabled=False,
    backup_dir=None,
    backup_interval=86400,
):
    if (
        isinstance(database, str)
        and database.startswith(("postgres://", "postgresql://"))
        and mode == "local"
    ):
        raise ValueError("Use accounts or production mode for PostgreSQL.")
    if mode not in {"local", "accounts", "production"}:
        raise ValueError("Unknown CORTEX_MODE.")
    shared = mode != "local"
    if background is not None and shared:
        raise ValueError("Only single-user local mode can run the sync worker.")
    secure = mode == "production"
    if secure and (not host or "*" in host or "/" in host):
        raise ValueError("Set CORTEX_HOST to the production hostname.")
    cookie = "__Host-cortex" if secure else "cortex_session"

    limiter = Limiter(rpm)
    metrics = Metrics()

    @asynccontextmanager
    async def lifespan(app):
        app.state.memory = Memory(database)
        app.state.classifier = Classifier(app.state.memory.encoder)
        if shared:
            app.state.accounts = Accounts(database)
            app.state.keys = Keys(database)
        temporary = attach(app.state.memory, redis_url) if redis_url else None
        app.state.worker = None
        if background is not None:
            # Lazy import keeps the server-only Docker image independent of the SDK.
            from .background import Worker

            app.state.worker = Worker(app.state.memory, background)
            app.state.worker.start()
        scheduler = None
        if backup_dir and not app.state.memory.pg:
            scheduler = Scheduler(database, backup_dir, metrics, backup_interval)
            scheduler.thread.start()
        try:
            yield
        finally:
            if scheduler:
                scheduler.stop()
            if app.state.worker:
                app.state.worker.stop()
            if temporary:
                temporary.client.close()
            app.state.memory.close()

    app = FastAPI(
        title="Cortex",
        version="0.12.0.dev1",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", host] + (["api"] if metrics_enabled else [])
        if secure
        else ["127.0.0.1", "localhost", "testserver"],
    )

    @app.middleware("http")
    async def private_responses(request: Request, call_next):
        start = monotonic()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
        finally:
            if (
                request.url.path.startswith(("/v1/", "/auth/"))
                and request.url.path != "/v1/health"
            ):
                metrics.record(status, monotonic() - start)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    if metrics_enabled:

        @app.get("/internal/metrics")
        def scrape():
            return Response(metrics.render(), media_type="text/plain; version=0.0.4")

    def charge(owner):
        retry = limiter.retry_after(owner)
        if retry:
            raise HTTPException(
                429,
                "Notebook request limit reached.",
                headers={"Retry-After": str(retry)},
            )

    def guard(request: Request):
        # A custom header forces cross-origin browser requests to preflight.
        # No CORS permissions are granted. The header is not an account token.
        if not shared:
            raise HTTPException(404, "Accounts disabled.")
        if request.headers.get("x-cortex-client") != "web":
            raise HTTPException(403, "Missing client header.")

    @app.post("/auth/login", dependencies=[Depends(guard)])
    def login(credentials: Credentials, request: Request, response: Response):
        accounts = app.state.accounts
        try:
            token = accounts.login(credentials.name, credentials.password)
        except Throttled:
            raise HTTPException(429, "Too many attempts. Retry in a minute.")
        if not token:
            raise HTTPException(401, "Invalid username or password.")
        accounts.logout(request.cookies.get(cookie))
        response.set_cookie(
            cookie, token, max_age=TTL, secure=secure, httponly=True, samesite="strict"
        )
        return {"name": credentials.name}

    @app.post("/auth/logout", dependencies=[Depends(guard)])
    def logout(request: Request, response: Response):
        app.state.accounts.logout(request.cookies.get(cookie))
        response.delete_cookie(cookie, secure=secure, httponly=True, samesite="strict")
        return {"signed_out": True}

    @app.get("/auth/me", dependencies=[Depends(guard)])
    def me(request: Request):
        identity = app.state.accounts.identity(request.cookies.get(cookie))
        return {"name": identity[1] if identity else None}

    def key_owner(request: Request):
        guard(request)
        identity = app.state.accounts.identity(
            request.cookies.get(cookie), include_revision=True
        )
        if (
            not identity
            or "authorization" in request.headers
            or request.headers.get("x-cortex-account", identity[1]) != identity[1]
        ):
            raise HTTPException(401, "A signed-in session is required.")
        charge(identity[0])
        return identity[0], identity[2]

    @app.post("/auth/keys")
    def issue(body: KeyRequest, owner: Annotated[tuple[str, int], Depends(key_owner)]):
        return app.state.keys.issue(*owner, **body.model_dump())

    @app.get("/auth/keys")
    def developer_keys(owner: Annotated[tuple[str, int], Depends(key_owner)]):
        return app.state.keys.listing(owner[0])

    @app.delete("/auth/keys/{key_id}")
    def revoke(key_id: str, owner: Annotated[tuple[str, int], Depends(key_owner)]):
        return {"revoked": app.state.keys.revoke(owner[0], key_id)}

    def namespace(profile: Profile, request: Request):
        if "authorization" in request.headers:
            # Never fall back to a cookie or a local key after a failed bearer check.
            scheme, _, token = request.headers["authorization"].partition(" ")
            if (
                not shared
                or scheme.lower() != "bearer"
                or not token
                or request.cookies.get(cookie)
            ):
                raise HTTPException(401, "Use one developer key.")
            grant = app.state.keys.resolve(token)
            if not grant:
                raise HTTPException(401, "Invalid or expired developer key.")
            write = (
                request.method != "GET"
                and request.scope["route"].name not in READ_POSTS
            )
            if profile != grant["profile"] or (
                write and grant["permission"] != "write"
            ):
                raise HTTPException(403, "Key does not allow this operation.")
            charge(grant["uid"])
            return grant["uid"] + ":" + profile
        if shared:
            guard(request)
            identity = app.state.accounts.identity(request.cookies.get(cookie))
            # A sign-in in another tab must not redirect an old draft to a new owner.
            if (
                not identity
                or request.headers.get("x-cortex-account", identity[1]) != identity[1]
            ):
                raise HTTPException(401, "Sign in again.")
            # A separator forbidden by Profile makes legacy notebooks disjoint.
            # Never accept an owner ID from a request parameter.
            charge(identity[0])
            return identity[0] + ":" + profile
        provided = request.headers.get("x-cortex-key", "")
        if not compare_digest(provided.encode(), (key or "local").encode()):
            raise HTTPException(401, "Invalid Cortex key.")
        charge("local")
        return profile

    Scoped = Annotated[str, Depends(namespace)]

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        # Validation errors normally include the submitted input. Never reflect
        # passwords or private messages in error payloads.
        return JSONResponse(
            {"detail": "Invalid input. Check field lengths and formats."},
            status_code=422,
        )

    @app.exception_handler(StaleVersion)
    async def stale(request, exc):
        return JSONResponse(
            {"detail": "Memory changed. Refresh and review the latest version."},
            status_code=409,
        )

    @app.exception_handler(ProviderError)
    async def offline(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.get("/")
    def home():
        return FileResponse(
            Path(__file__).with_name("index.html"),
            headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"},
        )

    @app.get("/v1/health")
    def health():
        with app.state.memory.connect() as db:
            db.execute("SELECT 1 FROM memories LIMIT 1")
        return {
            "ready": True,
            "storage": "postgresql" if app.state.memory.pg else "sqlite",
            "redis_configured": bool(redis_url),
            "version": app.version,
            "accounts": shared,
            "key_required": bool(key) and not shared,
            "ollama": bool(model),
        }

    api = APIRouter(prefix="/v1/{profile}")

    def current_worker(profile):
        worker = app.state.worker
        if worker and worker.profile == profile:
            return worker
        return None

    @api.get("/background")
    def sync_status(profile: Scoped):
        worker = current_worker(profile)
        return worker.status() if worker else {"state": "off"}

    @api.post("/background/{action}")
    def sync_control(profile: Scoped, action: Literal["pause", "resume", "now"]):
        worker = current_worker(profile)
        if not worker:
            raise HTTPException(404, "Background sync is off for this notebook.")
        return worker.command(action)

    @app.exception_handler(Unavailable)
    async def unavailable(request, exc):
        return JSONResponse(
            {
                "detail": "Temporary memory unavailable. Check Redis and refresh before retrying."
            },
            status_code=503,
        )

    def temporary():
        store = app.state.memory.temporary
        if store is None:
            raise Unavailable
        return store

    # A thread is scoped inside the authenticated profile, never a global room.
    @api.get("/short-term/{thread}")
    def recent(profile: Scoped, thread: Profile):
        return temporary().thread(profile, thread)

    @api.post("/short-term/{thread}")
    def jot(profile: Scoped, thread: Profile, note: Note):
        from .engine import clean

        return temporary().thread(profile, thread, "add", clean(note.text))

    @api.delete("/short-term/{thread}")
    def clear_recent(profile: Scoped, thread: Profile):
        return temporary().thread(profile, thread, "clear")

    @api.get("/sync")
    def sync_list(profile: Scoped):
        if not shared:
            raise HTTPException(404, "Choose an accounts server.")
        return replication.snapshot(app.state.memory, profile)

    @api.post("/sync")
    def sync_write(profile: Scoped, body: SyncChange):
        if not shared:
            raise HTTPException(404, "Choose an accounts server.")
        return replication.change(
            app.state.memory, profile, body.id, body.expected_version, body.text
        )

    @api.get("/memories")
    def listing(profile: Scoped):
        memory = app.state.memory
        preferences = memory.priorities(profile)
        return [
            row | {"priority": preferences.get((row["id"], row["version"]), 0)}
            for row in memory.list(profile)
        ]

    @api.post("/memories")
    def save(profile: Scoped, note: Note):
        return app.state.memory.save(profile, note.text)

    @api.patch("/memories/{mid}")
    def edit(profile: Scoped, mid: str, note: Edit):
        try:
            return app.state.memory.save(
                profile,
                note.text,
                replace_id=mid,
                source="edit",
                expected_version=note.expected_version,
            )
        except KeyError:
            raise HTTPException(404, "Memory missing.")

    @api.get("/memories/{mid}/history")
    def history(profile: Scoped, mid: str):
        return app.state.memory.history(profile, mid)

    @api.delete("/memories/{mid}")
    def delete(profile: Scoped, mid: str, expected_version: int | None = None):
        return {
            "versions_deleted": app.state.memory.delete(profile, mid, expected_version)
        }

    @api.post("/search")
    def search(profile: Scoped, q: Query):
        return app.state.memory.search(profile, **q.model_dump())

    @api.post("/context")
    def context(profile: Scoped, q: Context):
        return app.state.memory.context(profile, **q.model_dump())

    @api.get("/synthesis")
    def synthesis(profile: Scoped):
        return consolidation.synthesis(app.state.memory, profile)

    @api.post("/consolidate")
    def review_pairs(profile: Scoped, offset: int = 0, limit: int = 12):
        return consolidation.review(app.state.memory, profile, offset, limit)

    @api.get("/resolutions")
    def resolutions(profile: Scoped):
        return consolidation.decisions(app.state.memory, profile)

    @api.post("/resolutions")
    def resolve(profile: Scoped, body: Resolution):
        return consolidation.resolve(app.state.memory, profile, **body.model_dump())

    @api.delete("/resolutions/{token}")
    def undo_resolution(profile: Scoped, token: str):
        return consolidation.undo(app.state.memory, profile, token)

    @api.post("/journey")
    def learning_journey(profile: Scoped, body: Digest):
        return journey(app.state.memory, profile, **body.model_dump())

    @api.post("/inspect")
    def inspect_decision(profile: Scoped, body: Observation):
        # Even a request containing dry_run=false cannot persist anything.
        return observe(
            app.state.memory,
            profile,
            [m.model_dump() for m in body.messages],
            dry_run=True,
        )

    @api.post("/digest")
    def digest(profile: Scoped, body: Digest):
        return app.state.memory.digest(profile, **body.model_dump())

    @api.post("/trace")
    def trace(profile: Scoped, body: Trace):
        return app.state.memory.trace(profile, **body.model_dump())

    @api.post("/memories/{mid}/priority")
    def rate(profile: Scoped, mid: str, body: Rating):
        return app.state.memory.rate(profile, mid, **body.model_dump())

    @api.post("/observe")
    def automatic(profile: Scoped, body: Observation):
        return observe(app.state.memory, profile, **body.model_dump())

    @api.post("/preview")
    def preview(profile: Scoped, body: Conversation):
        # This route never writes. Only the quotes explicitly approved by the
        # caller should reach /import. The raw transcript stays out of SQLite.
        if body.method == "ollama" and not model:
            raise ProviderError("No Ollama model configured. Choose English rules.")
        classifier = app.state.classifier if body.method == "minilm" else None
        saved = app.state.memory.list(profile)
        quotes = (
            language_preview([m.model_dump() for m in body.messages], saved)
            if body.method == "flan"
            else extract(
                [m.model_dump() for m in body.messages],
                model if body.method == "ollama" else None,
                classifier,
            )
        )
        for row in saved:
            classify_unknown(row, classifier)
        for quote in quotes:
            quote["duplicate"] = any(row["text"] == quote["text"] for row in saved)
            quote["related"] = [
                row
                for row in saved
                if row["topic"] == quote["topic"] and quote["topic"] != "other"
            ]
        return quotes

    @api.post("/import")
    def apply(profile: Scoped, body: Batch):
        targets = [fact.replace_id for fact in body.facts if fact.replace_id]
        if len(set(targets)) != len(targets):
            raise ValueError("Select only one replacement per memory.")
        items = [
            fact.model_dump() | {"source": f"conversation · turn {fact.turn}"}
            for fact in body.facts
        ]
        try:
            return app.state.memory.save_many(profile, items)
        except KeyError:
            raise HTTPException(404, "A memory was removed. Preview again.")

    @api.post("/ask")
    def ask(profile: Scoped, body: Question):
        return app.state.memory.answer(profile, **body.model_dump())

    @api.get("/timeline")
    def timeline(profile: Scoped):
        return app.state.memory.timeline(profile)

    @api.get("/graph")
    def knowledge(profile: Scoped, as_of: AwareDatetime | None = None):
        return graph(app.state.memory.list(profile, as_of))

    app.include_router(api)
    return app


mode = os.getenv("CORTEX_MODE", "local")
settings = None
if mode == "local" and os.getenv("CORTEX_SYNC_PROFILE"):
    from .background import Settings

    settings = Settings.from_env()
app = create_app(
    configured("data/cortex.sqlite" if mode == "local" else "data/accounts.sqlite"),
    os.getenv("CORTEX_KEY"),
    os.getenv("CORTEX_OLLAMA_MODEL"),
    mode,
    os.getenv("CORTEX_HOST"),
    os.getenv("CORTEX_REDIS_URL"),
    background=settings,
    rpm=int(os.getenv("CORTEX_RPM", "240")),
    metrics_enabled=os.getenv("CORTEX_METRICS") == "1",
    backup_dir=os.getenv("CORTEX_BACKUP_DIR"),
    backup_interval=int(os.getenv("CORTEX_BACKUP_INTERVAL", "86400")),
)
