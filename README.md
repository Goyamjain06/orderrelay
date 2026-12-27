# OrderRelay

Checks supplier replies against orders using rules a manager has approved.

**Status:** Day 1 of 5. The API stores orders and replies. Comparing, deciding and the dashboard come next.

## Run it

You need Docker.

```bash
cp .env.example .env      # then change the password
docker compose up -d --build --wait db api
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

Send money as a string. JSON floats are refused, because floats cannot hold every price exactly.

## Test it

```bash
docker compose run --rm --build tests
```

Tests use their own database, `orderrelay_test`.

## Known limits

- There is no login. `approved_by` and `reviewer` are just typed names.
- A hard crash does not count as one of a message's 3 attempts, so a message that always crashes the worker would keep being retried.
