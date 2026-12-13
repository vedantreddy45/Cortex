"""Exercise a disposable loopback HTTP app, never an existing user notebook."""

import argparse
import json
import socket
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter, sleep

import httpx
import uvicorn

from cortex.api import create_app
from cortex.engine import Memory


def run(notes=1000, requests=1000, workers=16):
    if not 1 <= notes <= 10000 or not 1 <= requests <= 20000 or not 1 <= workers <= 64:
        raise ValueError("Use 1–10000 notes, 1–20000 requests and 1–64 workers.")
    with TemporaryDirectory() as tmp, socket.socket() as sock:
        path = Path(tmp) / "load.sqlite"
        memory = Memory(path)
        topics = ("algebra", "databases", "geometry", "astronomy", "biology")
        for start in range(0, notes, 40):
            memory.save_many(
                "lab",
                [
                    {"text": f"I study {topics[i % 5]} lesson {i}."}
                    for i in range(start, min(notes, start + 40))
                ],
            )
        sock.bind(("127.0.0.1", 0))
        # Exclude seeding and the warmup request. Explicitly raise the per-owner
        # ceiling here so the test measures throughput rather than 429 responses.
        server = uvicorn.Server(
            uvicorn.Config(create_app(path, rpm=requests + 10), log_level="warning")
        )
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                sleep(0.05)
            if not server.started:
                raise RuntimeError("Loopback server failed to start.")
            with httpx.Client(
                base_url=f"http://127.0.0.1:{sock.getsockname()[1]}/v1/lab/",
                headers={"X-Cortex-Key": "local"},
                timeout=30,
                trust_env=False,
            ) as client:

                def request(i):
                    start = perf_counter()
                    try:
                        if i % 20 == 0:
                            response = client.post(
                                "memories", json={"text": f"I enjoy activity {i}."}
                            )
                        else:
                            response = client.post(
                                "search",
                                json={
                                    "query": f"{topics[i % 5]} lesson {i % notes}",
                                    "limit": 3,
                                },
                            )
                        status = str(response.status_code)
                        if response.is_success and not response.json():
                            status = "empty"
                    except httpx.HTTPError:
                        status = "transport_error"
                    return status, 1000 * (perf_counter() - start)

                if request(1)[0] != "200":
                    raise RuntimeError("Warmup failed.")
                with ThreadPoolExecutor(workers) as pool:
                    start = perf_counter()
                    results = list(pool.map(request, range(requests)))
                    elapsed = perf_counter() - start
                statuses = Counter(item[0] for item in results)
                timings = sorted(item[1] for item in results)
                return {
                    "seed_notes": notes,
                    "requests": requests,
                    "concurrency": workers,
                    "write_requests": ceil(requests / 20),
                    "responses": dict(statuses),
                    "successful_rps": round(statuses["200"] / elapsed, 2),
                    **{
                        f"p{p}_ms": round(timings[ceil(requests * p / 100) - 1], 2)
                        for p in (50, 95, 99)
                    },
                }
        finally:
            server.should_exit = True
            thread.join(timeout=35)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes", type=int, default=1000)
    parser.add_argument("--requests", type=int, default=1000)
    parser.add_argument("--workers", type=int, default=16)
    report = run(**vars(parser.parse_args()))
    print(json.dumps(report, indent=2))
    if report["responses"].get("200") != report["requests"]:
        raise SystemExit(1)
