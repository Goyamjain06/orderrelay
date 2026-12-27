"""Sends replies to the API as fast as it can. Started by run.py in a container.

Prints JSON: which message IDs were acknowledged, and how long it took.
A message counts as acknowledged only after a complete 200 or 201 answer.
"""

import argparse
import http.client
import json
import statistics
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

from app.fake_data import generate

PROCESSES, THREADS = 4, 5  # 20 connections


def send_all(replies: list[dict], give_up_after: float) -> dict:
    """Send one share of the replies over one connection, retrying until acked."""
    conn = http.client.HTTPConnection("api", 8000, timeout=5)
    acked, latencies, errors = {}, [], 0
    for reply in replies:
        body = json.dumps(reply, default=str)
        deadline = time.monotonic() + give_up_after
        while time.monotonic() < deadline:
            start = time.perf_counter()
            try:
                conn.request("POST", "/replies", body, {"Content-Type": "application/json"})
                response = conn.getresponse()
                answer = json.loads(response.read())
                if response.status in (200, 201):
                    acked[reply["message_id"]] = answer["result"]
                    latencies.append(time.perf_counter() - start)
                    break
                errors += 1
            except (OSError, http.client.HTTPException, ValueError):
                errors += 1  # the API is down: reconnect and send it again
                conn.close()
            time.sleep(0.05)
    conn.close()
    return {"acked": acked, "latencies": latencies, "errors": errors}


def one_process(shares: list[list[dict]], give_up_after: float) -> list[dict]:
    with ThreadPoolExecutor(len(shares)) as pool:
        return list(pool.map(send_all, shares, [give_up_after] * len(shares)))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--give-up-after", type=float, default=60)
    args = parser.parse_args()

    replies = generate(args.count, args.seed)[1]
    n = PROCESSES * THREADS
    shares = [replies[i::n] for i in range(n)]
    with ProcessPoolExecutor(PROCESSES) as pool:
        list(pool.map(abs, range(PROCESSES)))  # start the processes first
        start = time.perf_counter()
        jobs = [pool.submit(one_process, shares[i::PROCESSES], args.give_up_after)
                for i in range(PROCESSES)]
        parts = [part for job in jobs for part in job.result()]
        seconds = time.perf_counter() - start

    acked = {k: v for part in parts for k, v in part["acked"].items()}
    latencies = [x * 1000 for part in parts for x in part["latencies"]]
    cuts = statistics.quantiles(latencies, n=100)
    print(json.dumps({
        "sent": len(replies),
        "seconds": round(seconds, 3),
        "latency_ms": {"p50": round(cuts[49], 1), "p95": round(cuts[94], 1),
                       "p99": round(cuts[98], 1)},
        "failed_requests": sum(part["errors"] for part in parts),
        "acked": acked,
    }))


if __name__ == "__main__":
    main()
