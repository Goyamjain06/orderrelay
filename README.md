# OrderRelay

Checks supplier replies against orders using rules a manager has approved.

**Status:** Day 4 of 5. A manager can write a rule in English, check it, dry run it, approve it and activate it through the API. The dashboard comes on Day 5.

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

## English to rule

The LLM is used once, to turn English into JSON. The worker never uses it.

It runs on your machine through [Ollama](https://ollama.com) by default:

```bash
ollama pull qwen3:8b
```

```bash
# 1. Convert. Returns a draft, or a question if the text is unclear.
curl -X POST http://localhost:8000/rules -H 'Content-Type: application/json' \
  -d '{"name": "Small delays", "text": "Accept delays up to 3 days if the price is the same."}'

# 2. Dry run on stored replies (use the rule_id and version from step 1).
curl -X POST http://localhost:8000/rules/2/versions/1/dry-run

# 3. Approve, then activate.
curl -X POST http://localhost:8000/rules/2/versions/1/approve \
  -H 'Content-Type: application/json' -d '{"approved_by": "Your name"}'
curl -X POST http://localhost:8000/rules/2/versions/1/activate
```

- Edit a rule with `POST /rules/2/versions` and new text. This adds a version that starts as a draft.
- Check `plain_english` in the answer before approving. Code writes it from the JSON, so it shows what the rule really does.
- If the active rules change after a dry run, the dry run is stale: do it again, then approve again.
- A dry run writes no decisions. It uses the newest 1,000 replies (`?limit=` up to 10,000).
- Rule 1, "Exact match", is installed as a draft and needs the same steps.

To try a sentence without saving anything:

```bash
docker compose run --rm api python -m app.convert "Reject anything over 20 days late"
```

Settings are in `.env.example`: `LLM_PROVIDER`, `OLLAMA_MODEL`, `LLM_TIMEOUT_SECONDS`. AWS Bedrock is the second provider. It was tested only with a mocked client, **never against real AWS**.

`benchmarks/english_rules.json` holds 30 rules for measuring accuracy on Day 5. No model has been run on them yet.

## Test it

```bash
docker compose run --rm --build tests
```

Tests use a fake LLM, so they need no model. They have their own database, `orderrelay_test`.

## Known limits

- There is no login. `approved_by` and `reviewer` are just typed names.
- A hard crash does not count as one of a message's 3 attempts, so a message that always crashes the worker would keep being retried.
