# Deploying Cortex on one machine

This is a small, single-host deployment. One FastAPI process owns sessions and runs MiniLM on the CPU. SQLite stores accounts, verifiers, vectors and all note versions in a Docker volume. Caddy is the only service with published ports.

```text
HTTPS → Caddy → private network → FastAPI → notebook volume
                                         → local ONNX models
                                         → private Redis 7.4
```

## Local deployment in this workspace

The project name below selects the isolated deployment used during verification. Run from the repository root. The account commands prompt privately. Choose your own password of 12–256 characters.

```bash
docker compose -p cortexlab03 ps
docker compose -p cortexlab03 exec api python -m cortex.accounts create student1
docker compose -p cortexlab03 logs --tail=50 api
```

Visit https://localhost:18443. The local certificate authority is private to Caddy. Browsers without its trust certificate will warn. For everyday study use `./shared.sh` on loopback without changing browser trust. To verify TLS at the command line, export only the public root.

```bash
docker compose -p cortexlab03 exec -T edge cat /data/caddy/pki/authorities/local/root.crt > deploy/local-root.crt
curl --cacert deploy/local-root.crt https://localhost:18443/v1/health
```

Stop the lab with `docker compose -p cortexlab03 stop`. Restart with `docker compose -p cortexlab03 start`. Do not remove volumes unless you intend to erase all accounts, memories and certificates.

## Rebuild from a clean checkout

Use a Linux host with Docker Compose and Python 3.14. First run the model setup for all seven verified files. Download wheels on the target Linux architecture so native libraries match the image. The build expects the seven verified model files and wheel cache. Both are excluded from Git.

```bash
python3 setup_model.py
python3 -m pip download --only-binary=:all: -r requirements.txt -d deploy/wheels
docker build --network=none -t cortex-memory:0.12-dev .
docker compose -p cortexlab03 config -q
docker compose -p cortexlab03 up -d --wait --no-build
COMPOSE_PROJECT_NAME=cortexlab03 python3 deploy/smoke.py
```

The smoke test uses the default localhost ports. It creates two random accounts, tests HTTPS, checks isolation, deletes its example note and disables the accounts. Their disabled rows remain. The optional `--restart` flag restarts the API to check storage and session expiry. Use that only in a disposable installation. It signs everyone out.

## Moving to a public host

Use a server you control. Point a domain at it, allow inbound TCP 80 and 443 and make sure both ports are free. Use a separate Compose project for this installation. Set these values in the server's private .env file, replacing the example hostname with your actual domain.

```dotenv
CORTEX_HOST=memory.example.org
CORTEX_BIND=0.0.0.0
CORTEX_HTTP_PORT=80
CORTEX_HTTPS_PORT=443
```

Build as above, then run these commands on the server.

```bash
docker compose -p cortexprod config -q
docker compose -p cortexprod up -d --wait --no-build
docker compose -p cortexprod exec api python -m cortex.accounts create student1
docker compose -p cortexprod ps
docker compose -p cortexprod logs --tail=80 edge
curl --fail https://memory.example.org/v1/health
```

Use the real domain in the last command. Check the certificate, verify that a second account cannot see the first account's notes and test recovery before storing important data. Caddy needs internet access for public certificates. The API has an internal network, a read-only image filesystem and a writable data volume. It runs as UID 10001. Local Ollama is intentionally outside this deployment.

## Account operations

Use the correct project name for each installation. A reset also re-enables a disabled account. Both operations revoke earlier sessions on the next authenticated request. There is no public registration endpoint.

```bash
docker compose -p cortexprod exec api python -m cortex.accounts reset student1
docker compose -p cortexprod exec api python -m cortex.accounts disable student1
```

## Local monitoring and backups

The optional [monitoring overlay](../compose.monitor.yaml) adds Prometheus on the private network and a read-only [Grafana dashboard](http://127.0.0.1:13000) on loopback. It reports request rates, latency, throttling, availability and SQLite backup health. Anyone with access to the local dashboard can see these metrics. The API counts up to 240 authenticated notebook requests per owner per rolling minute by default. A 429 response includes a retry delay.

The base Compose API takes a verified SQLite snapshot at startup when one is due, then daily by default. It retains seven in a separate local volume. The PostgreSQL overlay uses a separate worker with pg_dump and archive validation. Restore into an isolated database with pgvector available. Installing that extension may require a database administrator. Neither setup protects against loss of the machine. The standalone quick start leaves scheduling off by default.

## Backup and recovery drill

A database copy contains every account and password verifier. Protect it like the live database. Pick a unique filename each time. The copy command checks integrity and refuses overwrites.

```bash
umask 077
docker compose -p cortexprod exec api python -m cortex.backup /data/cortex.sqlite /data/snapshot-01.sqlite
docker compose -p cortexprod cp api:/data/snapshot-01.sqlite ./snapshot-01.sqlite
python3 -m cortex.backup snapshot-01.sqlite restored-01.sqlite
CORTEX_DB=restored-01.sqlite CORTEX_MODE=accounts PORT=8011 ./run.sh
```

Verify a known account, its current notes and an older version in the restored copy. Keep encrypted off-host backups. Do not mount the live volume into two running APIs. Before upgrading, record the current image ID and keep the old image tagged for rollback. If a release fails, stop it, switch back to the saved image and verify database compatibility before starting.

## Limits and monitoring

Check container health, available disk space and failed logins. The login limiter permits six attempts per username and forty overall in a rolling minute, including successful logins. It resets at process restart. A shared network deployment still needs independent operational monitoring and network abuse controls. Session storage is in memory. Restarting loses sessions but keeps notebooks. Do not add workers or replicas without moving session and rate-limit state into a shared service. SQLite and full vector scans suit a modest notebook collection. This deployment has no high availability or automated offsite backup.

## Redis in v0.7

Compose starts Redis on the internal network with no published port. The API uses the service name `redis`. Snapshots and append-only persistence are disabled. Restarting Redis clears temporary threads and cached vectors. SQLite backups omit these values. A restored copy needs its own Redis instance to avoid sharing a namespace with the original.

At the 64 MiB Redis limit the service rejects new writes rather than evicting live plans. Durable search continues on cache failure. Refresh a temporary thread before retrying a failed append. Check connectivity using `docker compose -p cortexlab03 exec redis redis-cli ping`. The health flag `redis_configured` indicates configuration only. The HTTPS smoke test exercises actual reads, writes and cross-account isolation.

## PostgreSQL and pgvector

[Lesson 17](../docs/CLOUD.md) shows the optional Compose overlay. Keep PostgreSQL and Redis on private networks. The default Compose file continues to use SQLite. The overlay creates a fresh database and an application role. The database container receives the bootstrap credentials and the API receives only its application connection string. Keep environment files and resolved Compose output private.

For a managed PostgreSQL instance, provision the vector extension and an application role with an owned schema first. Set the server's `CORTEX_DATABASE_URL` to a PostgreSQL URI via the deployment secret store. Use TLS with server identity verification for remote database connections. Set `CORTEX_MODE=production`, configure `CORTEX_HOST` and HTTPS, and give the API network access to that database. The default Compose API network is internal. Keep this variable out of the single-user client process. The account CLI must run with the same database settings as its server.

Use `python -m cortex.accounts create student1` inside the configured API container. Verify `/v1/health` reports PostgreSQL before creating accounts. Existing accounts and historical versions are never copied from SQLite automatically. A fresh volume is a separate installation. Keep a SQLite backup before syncing.

Use PostgreSQL-native backups such as pg_dump and test a restore with the matching extension, schema and role. The SQLite backup helper applies only to SQLite. A restored database can contain older key verifiers, deletion markers and account revisions. Invalidate old keys and review notebook pairings before reconnecting devices. Keep one API process for in-memory browser sessions. The current release uses one database connection per operation and exact search. Measure workload and database limits before scaling.
