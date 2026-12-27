# OrderRelay

Checks supplier replies against orders using rules a manager has approved.

**Status:** Day 2 of 5. Replies are stored, compared with their orders and processed by a worker. There are no rules yet, so every reply is sent for human approval.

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

## Test it

```bash
docker compose run --rm --build tests
```

Tests use their own database, `orderrelay_test`.

## Known limits

- There is no login. `approved_by` and `reviewer` are just typed names.
- A hard crash does not count as one of a message's 3 attempts, so a message that always crashes the worker would keep being retried.
