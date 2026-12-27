# OrderRelay

Checks supplier replies against orders using rules a manager has approved.

**Status:** Day 3 of 5. A worker decides replies with versioned JSON rules and writes an audit log. Rules cannot be approved or activated through the app yet, so every real reply still goes to a human.

## Run it

You need Docker.

```bash
cp .env.example .env      # then change the password
docker compose up -d --build --wait db api worker
docker compose run --rm api python -m app.fake_data --count 1000 --seed 42
```

API docs: http://localhost:8000/docs

Send a reply (run it twice: the second one is reported as a duplicate):

```bash
curl -X POST http://localhost:8000/replies \
  -H 'Content-Type: application/json' \
  -d '{"message_id": "MSG-1", "order_id": "ORD-42-000001", "item": "laptop",
       "quantity": 80, "unit_price": "50500.00", "delivery_date": "2026-01-04"}'
```

If a `message_id` arrives again with different content, the first message is kept and the response lists the fields that differ.

Send money as a string. JSON floats are refused, because floats cannot hold every price exactly.

## Watch the worker

```bash
docker compose logs -f worker                     # live decisions
docker compose up -d --scale worker=2 worker      # run two workers
curl http://localhost:8000/failed-replies         # replies that failed 3 times
curl -X POST http://localhost:8000/failed-replies/1/retry   # retry one, by its id
```

A reply gets at most 3 attempts, waiting 5 and then 30 seconds in between. After that it is marked `failed` until someone retries it.

## Rules

A rule is JSON with one or more clauses. "Accept delays up to 3 days if the price is the same" becomes:

```json
{"clauses": [{
  "id": "accept_short_delay_same_price",
  "outcome": "auto_accept",
  "conditions": [
    {"field": "days_late", "operator": "lte", "value": 3},
    {"field": "price_increase_percent", "operator": "eq", "value": "0"}
  ]
}]}
```

- All conditions in a clause must match.
- Each field works in one direction: `days_late` never matches an early delivery, not even `eq 0`.
- An `auto_accept` clause must have a condition on every field that differs. Two clauses cannot combine to accept.
- A human decides when nothing matches, matching clauses disagree, or the order is unknown.
- A wrong item also goes to a human, unless a reject clause says `item_matches` is `false`.

The schema is in `backend/app/rules.py` and the engine in `backend/app/decide.py`.

## Test it

```bash
docker compose run --rm --build tests
```

Tests use their own database, `orderrelay_test`.

## Known limits

- There is no login. `approved_by` and `reviewer` are just typed names.
- A hard crash does not count as one of a message's 3 attempts, so a message that always crashes the worker would keep being retried.
