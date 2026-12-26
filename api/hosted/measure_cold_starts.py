"""Measures the first visitor's wait on the hosted copy: from a sleeping GPU worker to ready.

For each run it waits until the worker is asleep (the status route never wakes it), asks it to
start, and records the seconds until ready and which GPU it got. Run billing before and after
(`modal billing report --for today --json`) to get the cost; this script needs no Modal tokens.

    python -m hosted.measure_cold_starts https://privaterag-app.vercel.app 3 out.json
"""

import json
import sys
import time
import uuid
from pathlib import Path

import httpx


def main(site: str, runs: int, out: Path) -> None:
    headers = {"X-PrivateRAG": "1", "X-Visitor": str(uuid.uuid4())}
    client = httpx.Client(base_url=site.rstrip("/"), headers=headers, timeout=60)
    results = []
    for run in range(runs):
        while (state := client.get("/api/worker/status").json()["state"]) != "asleep":
            if state == "limit":
                raise SystemExit("the daily GPU limit is reached")
            time.sleep(10)
        if run:  # the status guesses "asleep" from the idle window; let the container really stop
            time.sleep(90)
        start = time.time()
        reply = client.post("/api/worker/start").json()
        while reply["state"] != "ready":
            if reply["state"] in ("limit", "asleep") and time.time() - start > 5:
                raise SystemExit(f"run {run + 1}: worker state {reply['state']}")
            time.sleep(2)
            reply = client.get("/api/worker/status").json()
        results.append({"wait_s": round(time.time() - start, 1), "gpu": reply.get("gpu", "")})
        print(f"run {run + 1}: ready after {results[-1]['wait_s']} s on {results[-1]['gpu']}")
    out.write_text(json.dumps({"site": site, "measured": time.ctime(), "runs": results}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), Path(sys.argv[3]))
