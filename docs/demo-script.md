# Demo video script (2 minutes)

## Before recording

```bash
docker compose up -d --build --wait db api worker web
docker compose run --rm api python -m app.fake_data --count 1000 --seed 42
docker compose run --rm api python -m app.convert "Reject anything over 20 days late"
```

The last command loads the model into memory, so the first conversion on camera is quick. It saves nothing. Open http://localhost:3000 and keep a terminal next to it.

## Script

| Time | On screen | Say |
|---|---|---|
| 0:00 | Overview page | "A company orders 100 laptops. The supplier replies: 80 available, 3 days late, 500 rupees more per unit. Checking thousands of replies like this by hand is slow. OrderRelay checks them with rules that a manager writes in English." |
| 0:15 | Approval queue | "Every order is compared with its reply, and the differences are highlighted. No rule is active yet, so everything waits for a person." |
| 0:25 | Rules. Type "accept small delays", click **Convert to a draft** | "If a rule is vague, it asks a question. It does not guess a number, and it saves nothing." |
| 0:38 | Type "Accept delays up to 3 days if the price is the same. Send anything above a 5% price increase for approval." Convert | "A local language model turns this into JSON, once. The summary on the right is written by code from that JSON, not by the model. So if the model misunderstood, the manager can see it." |
| 0:55 | Click **Dry run**, point at the counts and samples | "The dry run tests the rule on the 1,000 stored replies and writes no decisions. It shows what would be accepted, what changes, and examples." |
| 1:08 | Type a name, **Approve**, then **Activate** | "Only an approved rule can be active. From here, plain Python makes every decision. The worker never calls the model." |
| 1:18 | Terminal: `docker compose run --rm api python -m app.fake_data --count 5000 --seed 7` then at once `docker kill -s KILL orderrelay-worker-1` | "Now 5,000 new replies arrive, and I kill the worker with kill dash nine." |
| 1:32 | Overview: the waiting number stands still. Terminal: `docker start orderrelay-worker-1` | "The decision, its audit row and the status are saved in one transaction. So nothing is half done. I start the worker, and it continues." |
| 1:43 | Audit log | "Each decision shows the exact rule and version, and the differences it saw." |
| 1:50 | README, results section | "In my crash test, 10,000 messages were acknowledged and none were lost or decided twice. The local model got 25 of 30 test rules right, which is why a person approves every rule. Thanks for watching." |
