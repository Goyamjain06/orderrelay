"""Measure OrderRelay in a throwaway copy of the whole stack.

    python3 benchmarks/run.py speed        # benchmark 1 and 2
    python3 benchmarks/run.py crash        # benchmark 3
    python3 benchmarks/run.py rules --model qwen3:8b        # benchmark 4

Needs Docker and a .env file, and only the Python standard library. It uses the
Compose project "orderrelay_bench" with its own database, which is deleted
afterwards. The real app and its data are not touched.
"""

import argparse
import json
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from watchdog import step, watch

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "benchmarks" / "results"
COMPOSE = ["docker", "compose", "-p", "orderrelay_bench",
           "-f", "docker-compose.yml", "-f", "benchmarks/compose.yml"]
SEED = 42
TIME_LIMIT = {"speed": 900, "crash": 300, "rules": 1200}  # seconds; normal runs need far less

# The rules that are active in every run. "Exact match" is also activated.
RULES = {
    "Small delays": [
        ("auto_accept", [("days_late", "lte", 3), ("price_increase_percent", "eq", "0")]),
        ("human_approval", [("price_increase_percent", "gt", "5")]),
    ],
    "Too late": [("reject", [("days_late", "gte", 7)])],
}


def run(*command, **options) -> str:
    done = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, **options)
    if done.returncode:
        sys.exit(f"{' '.join(command)}\n{done.stdout[-2000:]}\n{done.stderr[-2000:]}")
    return done.stdout.strip()


def compose(*args, **options) -> str:
    return run(*COMPOSE, *args, **options)


def sql(query: str) -> str:
    return compose("exec", "-T", "db", "sh", "-c",
                   'psql -v ON_ERROR_STOP=1 -At -F, -U "$POSTGRES_USER" -d "$POSTGRES_DB"',
                   input=query)


def number(query: str) -> int:
    return int(sql(query))


def python(code: str) -> str:
    """Run Python inside a one-off API container."""
    return compose("run", "--rm", "-T", "--no-deps", "api", "python", "-c", code)


def client(count: int, seed: int = SEED) -> list[str]:
    return [*COMPOSE, "run", "--rm", "-T", "--no-deps", "-e", "PYTHONPATH=/srv",
            "-v", f"{ROOT}/benchmarks:/benchmarks:ro", "api",
            "python", "/benchmarks/client.py", "--count", str(count), "--seed", str(seed)]


def wait_for(query: str, value: int, timeout: float = 600) -> None:
    deadline = time.monotonic() + timeout
    while number(query) != value:
        if time.monotonic() > deadline:
            sys.exit(f"Timed out: {query} is {number(query)}, expected {value}")
        time.sleep(0.5)


PENDING = "SELECT count(*) FROM replies WHERE status = 'pending'"


def fresh_stack(count: int) -> None:
    """New database, all orders loaded, rules activated through the real API."""
    compose("down", "-v", "--remove-orphans")
    compose("up", "-d", "--wait", "db", "api")
    # 200 old replies, only so that the dry run has something to test on.
    python("from app.fake_data import generate, load; load(*generate(200, 1)[:2])")
    for name, clauses in RULES.items():
        definition = {"clauses": [
            {"id": f"clause_{i}", "outcome": outcome, "conditions": [
                {"field": f, "operator": o, "value": v} for f, o, v in conditions]}
            for i, (outcome, conditions) in enumerate(clauses, 1)]}
        sql(f"""WITH r AS (INSERT INTO rules (name) VALUES ('{name}') RETURNING id)
                INSERT INTO rule_versions (rule_id, version, source_text, written_by, definition)
                SELECT id, 1, 'benchmark', 'benchmark author', '{json.dumps(definition)}' FROM r""")
    python("""
import httpx
api = httpx.Client(base_url="http://api:8000", timeout=60)
for rule in api.get("/rules").json():
    path = f"/rules/{rule['rule_id']}/versions/1"
    for step, body in (("dry-run", {}), ("approve", {"approved_by": "benchmark"}), ("activate", {})):
        api.post(f"{path}/{step}", json=body).raise_for_status()
""")
    compose("up", "-d", "worker")
    wait_for(PENDING, 0)
    compose("stop", "worker")
    python(f"""
from sqlalchemy import text
from app.db import engine
from app.fake_data import generate
with engine.begin() as conn:
    conn.execute(text("INSERT INTO orders VALUES (:order_id, :item, :quantity, :unit_price, :delivery_date)"),
                 generate({count}, {SEED})[0])
""")
    sql("VACUUM ANALYZE")


def time_workers(workers: int, count: int) -> float:
    """Seconds from the moment all workers may start until the last decision."""
    # Workers start slowly and not together. This lock holds them all back, so
    # start-up time is not measured.
    gate = subprocess.Popen(
        [*COMPOSE, "exec", "-T", "db", "sh", "-c",
         'psql -qAt -U "$POSTGRES_USER" -d "$POSTGRES_DB"'],
        cwd=ROOT, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    gate.stdin.write("BEGIN; LOCK TABLE replies IN ACCESS EXCLUSIVE MODE; SELECT 'locked';\n")
    gate.stdin.flush()
    assert gate.stdout.readline().strip() == "locked"
    compose("up", "-d", "--scale", f"worker={workers}", "worker")
    blocked = ("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
               "AND query LIKE '%pg_try_advisory_lock%' AND pid <> pg_backend_pid()")
    wait_for(blocked, workers, timeout=60)
    start = gate.communicate("SELECT extract(epoch FROM clock_timestamp()); COMMIT;\n")[0]
    wait_for(PENDING, 0)
    # decided_at is when the decision's transaction began, a few ms before its end.
    end = sql("SELECT extract(epoch FROM max(decided_at)) FROM decisions")
    return round(float(end) - float(start.strip()), 3)


def machine() -> dict:
    def mac(name: str) -> str:
        return run("sysctl", "-n", name) if platform.system() == "Darwin" else "?"

    power = run("pmset", "-g", "batt").splitlines()[0] if platform.system() == "Darwin" else "?"
    return {
        "cpu": mac("machdep.cpu.brand_string") if platform.system() == "Darwin"
               else platform.processor(),
        "ram_gb": round(int(mac("hw.memsize")) / 2**30) if platform.system() == "Darwin" else "?",
        "os": platform.platform(),
        "power": power,
        "docker": run("docker", "info", "--format",
                      "{{.ServerVersion}}, {{.NCPU}} CPUs, {{.MemTotal}} bytes of memory"),
        "commit": run("git", "rev-parse", "--short", "HEAD"),
        "uncommitted_changes": bool(
            run("git", "status", "--porcelain", "--", ".", ":!benchmarks/results")),
    }


def unload_models() -> list[str]:
    """Free the memory used by Ollama. Returns the names that were loaded."""
    try:
        listed = subprocess.run(["ollama", "ps"], text=True, capture_output=True).stdout
    except FileNotFoundError:
        return []
    names = [line.split()[0] for line in listed.splitlines()[1:] if line.strip()]
    for name in names:
        run("ollama", "stop", name)
    return names


def save(name: str, data: dict) -> None:
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{name}.json"
    path.write_text(json.dumps({
        "command": "python3 " + " ".join(["benchmarks/run.py", *sys.argv[1:]]),
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "machine": machine(), **data,
    }, indent=2) + "\n")
    print(f"saved {path.relative_to(ROOT)}")


def speed(count: int, repeats: int) -> None:
    runs = []
    # Alternate 1 and 2 workers, so slow drift of the machine hits both equally.
    for repeat in range(1, repeats + 1):
        for workers in (1, 2):
            name = f"repeat {repeat} of {repeats}, {workers} worker(s)"
            step(f"{name}: preparing a fresh stack")
            unloaded = unload_models()
            fresh_stack(count)
            step(f"{name}: sending {count} replies")
            sent = json.loads(run(*client(count)))
            assert Counter(sent["acked"].values()) == {"accepted": count}, "not all accepted"
            assert number(PENDING) == count
            step(f"{name}: workers are deciding")
            seconds = time_workers(workers, count)
            outcomes = dict(line.split(",") for line in sql(f"""
                SELECT outcome, count(*) FROM decisions JOIN replies r ON r.id = reply_id
                WHERE message_id LIKE 'MSG-{SEED}-%' GROUP BY 1""").splitlines())
            runs.append({
                "repeat": repeat, "workers": workers,
                "receive_seconds": sent["seconds"],
                "receive_latency_ms": sent["latency_ms"],
                "receive_failed_requests": sent["failed_requests"],
                "process_seconds": seconds,
                "outcomes": {k: int(v) for k, v in outcomes.items()},
                "ollama_models_unloaded_before": unloaded,
            })
            print(json.dumps(runs[-1]), flush=True)
    receive = round(statistics.median(r["receive_seconds"] for r in runs), 3)
    summary = {"receive_median_seconds": receive,
               "receive_median_per_second": round(count / receive)}
    for workers in (1, 2):
        median = statistics.median(
            r["process_seconds"] for r in runs if r["workers"] == workers)
        summary[f"process_median_seconds_{workers}_workers"] = median
        summary[f"process_median_per_second_{workers}_workers"] = round(count / median)
    save("1_speed", {"replies": count, "summary": summary, "runs": runs})
    print(json.dumps(summary, indent=2))
    resend(count)


def resend(count: int) -> None:
    """Benchmark 2: the same messages again, with the workers still running."""
    def totals():
        return {t: number(f"SELECT count(*) FROM {t}")
                for t in ("replies", "decisions", "audit_log")}

    step(f"sending the same {count} replies again")
    before = totals()
    sent = json.loads(run(*client(count)))
    time.sleep(5)  # time for a worker to do something wrong
    after = totals()
    result = {
        "resent": count, "answers": Counter(sent["acked"].values()),
        "resend_seconds": sent["seconds"], "before": before, "after": after,
        "extra_replies": after["replies"] - before["replies"],
        "extra_decisions": after["decisions"] - before["decisions"],
        "pending_after": number(PENDING),
    }
    save("2_duplicates", result)
    print(json.dumps(result, indent=2))


def crash(count: int) -> None:
    """Benchmark 3: kill -9 the API and the workers again and again mid-run."""
    step("preparing a fresh stack")
    unload_models()
    fresh_stack(count)
    old = number("SELECT count(*) FROM decisions")
    compose("up", "-d", "--scale", "worker=2", "worker")
    api = compose("ps", "-q", "api").split()
    workers = compose("ps", "-q", "worker").split()
    victims = [api[0], workers[0], api[0], workers[1]]

    # Into a file, not a pipe: nobody reads while we kill things, and a full
    # pipe would block the client for ever.
    output = tempfile.TemporaryFile("w+")
    sender = subprocess.Popen(client(count), cwd=ROOT, text=True,
                              stdout=output, stderr=subprocess.DEVNULL)
    wait_for("SELECT least(count(*), 1) FROM replies WHERE message_id LIKE 'MSG-42-%'", 1)
    kills = []

    def kill(container: str) -> None:
        step(f"kill -9 number {len(kills) + 1}")
        sending = sender.poll() is None
        run("docker", "kill", "--signal", "KILL", container)
        code = run("docker", "wait", container)
        kills.append({
            "target": "api" if container in api else "worker", "exit_code": int(code),
            "client_still_sending": sending, "pending": number(PENDING),
            "stored": number("SELECT count(*) FROM replies") - old,
        })
        print(json.dumps(kills[-1]), flush=True)
        run("docker", "start", container)

    while sender.poll() is None:
        kill(victims[len(kills) % len(victims)])
        time.sleep(0.7)
    # The client is done; keep killing workers while they finish the queue.
    while number(PENDING) > 1000 and len(kills) < 60:
        kill(workers[len(kills) % 2])
        time.sleep(1.5)
    step("workers are finishing the queue")
    wait_for(PENDING, 0)
    step("checking every acknowledged message")

    output.seek(0)
    sent = json.loads(output.read())
    acked = set(sent["acked"])
    rows = {}
    for line in sql("""
        SELECT r.message_id, r.status, count(DISTINCT d.id), count(a.id)
        FROM replies r LEFT JOIN decisions d ON d.reply_id = r.id
        LEFT JOIN audit_log a ON a.decision_id = d.id
        WHERE r.message_id LIKE 'MSG-42-%' GROUP BY r.id""").splitlines():
        message, status, decisions, audits = line.split(",")
        rows[message] = (status, int(decisions), int(audits))
    # The table cannot hold a double decision (UNIQUE), so also look for a
    # message that two workers, or one worker twice, reported as decided.
    logs = "\n".join(
        subprocess.run(["docker", "logs", w], text=True, capture_output=True).stderr
        for w in workers)
    reported = Counter(line.split("decided ")[1].split(":")[0]
                       for line in logs.splitlines() if "decided MSG-42-" in line)
    result = {
        "sent": count, "acknowledged": len(acked),
        "kills": dict(Counter(k["target"] for k in kills)),
        "kills_while_client_was_sending": dict(Counter(
            k["target"] for k in kills if k["client_still_sending"] and k["stored"] < count)),
        "kills_while_replies_were_waiting": dict(Counter(
            k["target"] for k in kills if k["pending"] > 0)),
        "failed_requests_seen_by_client": sent["failed_requests"],
        "acknowledged_only_after_resend": Counter(sent["acked"].values())["duplicate"],
        "acknowledged_but_not_stored": len(acked - set(rows)),
        "acknowledged_but_not_decided": sum(
            rows.get(m, ("", 0, 0))[:2] != ("done", 1) for m in acked),
        "messages_with_double_decisions": sum(d > 1 for _, d, _ in rows.values()),
        "messages_reported_decided_twice_in_worker_logs": sum(
            n > 1 for n in reported.values()),
        "decisions_without_exactly_one_audit_row": sum(
            a != d for _, d, a in rows.values()),
        "kill_log": kills,
    }
    save("3_crash", result)
    (RESULTS / "3_crash_acknowledged_ids.txt").write_text("\n".join(sorted(acked)) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "kill_log"}, indent=2))


def rules(model: str) -> None:
    """Benchmark 4: convert the 30 English rules once, with one model loaded."""
    unload_models()
    step(f"loading {model}")
    # Loaded before the timing starts, with the same context size the app uses.
    run("curl", "-sSf", "http://localhost:11434/api/generate", "-d",
        json.dumps({"model": model, "options": {"num_ctx": 8192}}))
    seen = set()
    command = [*COMPOSE, "run", "--rm", "-T", "--no-deps", "-e", "PYTHONPATH=/srv",
               "-e", "LLM_PROVIDER=ollama", "-e", f"OLLAMA_MODEL={model}",
               "-v", f"{ROOT}/benchmarks:/benchmarks:ro", "api",
               "python", "/benchmarks/evaluate_rules.py"]
    output = tempfile.TemporaryFile("w+")
    evaluation = subprocess.Popen(command, cwd=ROOT, text=True, stdout=output)
    step(f"{model} is converting the 30 rules")
    while evaluation.poll() is None:
        # Another program could load a model and make the times unfair.
        seen |= {line.split()[0] for line in run("ollama", "ps").splitlines()[1:]}
        time.sleep(1)
    if evaluation.returncode:
        sys.exit("The evaluation failed")
    output.seek(0)
    result = json.loads(output.read())
    save(f"4_rules_{model.replace(':', '-')}", {
        "models_loaded_during_run": sorted(seen),
        "ollama": run("ollama", "--version"), **result})
    print(json.dumps({k: v for k, v in result.items() if k != "results"}, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("benchmark", choices=["speed", "crash", "rules"])
    parser.add_argument("--count", type=int, default=10_000)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--model", default="qwen3:8b", help="for rules")
    parser.add_argument("--time-limit", type=float, help="seconds")
    args = parser.parse_args()

    def clean_up() -> None:
        compose("down", "-v", "--remove-orphans")

    watch(args.time_limit or TIME_LIMIT[args.benchmark], clean_up)
    step("building images")
    compose("build", "--quiet", "api", "worker", "migrate")
    try:
        if args.benchmark == "speed":
            speed(args.count, args.repeats)
        elif args.benchmark == "crash":
            crash(args.count)
        else:
            rules(args.model)
    finally:
        clean_up()


if __name__ == "__main__":
    main()
