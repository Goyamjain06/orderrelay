# OrderRelay

Checks supplier replies against orders, using rules that a manager writes in English.

**[Try the live demo](https://orderrelay-demo.onrender.com)**. It sleeps when nobody uses it, so the first load can take a minute or more.

**[Watch the demo video](https://www.youtube.com/watch?v=fHkqimi8F_Q)**

![The dry run: 426 of 1,000 synthetic past replies would no longer need a person](docs/screenshots/desktop/05-step3-dry-run.png)

## The problem

A company orders 100 laptops. The supplier replies: 80 available, 3 days late, ₹500 more per unit. Should someone accept that? Checking thousands of such replies by hand is slow.

With OrderRelay, a manager writes a rule once:

> Accept delays up to 3 days if the price is the same. Send anything above a 5% price increase for approval.

A language model converts it to JSON **one time**. The manager checks it, tests it on old replies and approves it. After that, plain Python decides every reply. When in doubt, a person decides.

It reads simple JSON replies, and purchase order acknowledgments in XML where every line gets its own decision.

## Where this fits

ERPs already have tolerance rules and approval workflows for supplier changes. This project does not replace them. It explores three things on top:

- **Rules in plain English**, turned into strict JSON that a manager approves
- **A dry run** on stored replies before a rule can decide anything
- **An audit trail** with the exact rule version and the differences it saw

It is a learning project. It is **not connected to any ERP** and is not affiliated with or endorsed by Oracle.

## Purchase order acknowledgments (XML)

`POST /acknowledgments` accepts a message modelled on Oracle's public documentation for the "Oracle Purchase Order Acknowledgment Inbound Transformation V2" (release 26D). See [the sample](samples/acknowledgment.xml) and the supplier's [revised answer](samples/acknowledgment-revised.xml).

| The supplier sends | Result |
|---|---|
| Accept, or a new price, quantity or promised delivery date | The rule engine decides. All changes on a line are judged together. |
| A rejected line, or a rejected PO | `reject`, reason "Rejected by the supplier" |
| Backorder, partial backorder, hold, item substitution, new unit of measure, part number correction | A person decides |
| Unknown code, unknown field, unreadable value, contradiction, or a line that does not match our PO | A person decides |

- **All or nothing:** the raw message and all its lines are saved in one transaction. A repeated message ID creates nothing.
- **Safe parsing:** every DOCTYPE and entity is refused. The limit is 1 MB and 1,000 lines.
- **Change order preview:** accepted changes are shown as the change order an ERP would need. It is only a preview and nothing is sent.
- **Different from the documentation:** an unclear message is documented as "Skipped". Here a person sees the affected lines instead.
- **Price given twice:** if a line has a price under both a line change and a price change, the price change wins, as documented under [Line Changes](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26d/facmm/line-changes-0.html).
- **Message ID:** it comes in our own `X-Message-ID` HTTP header, because we found no such field documented for this message.

### When the supplier answers again

- **The newest received answer for a line is the current one.** "Newest" means the order in which we received the messages, not any date inside them.
- It is compared with **the original purchase order**, not with changes that were already accepted. If the PO says 1 February, 3 February was accepted and the supplier now says 5 February, the line is 4 days late.
- An older answer that nobody has settled shows as "superseded". It leaves the approval queue and cannot be approved. If the worker had not decided it yet, it never will.
- Old decisions, reviews and audit rows never change. The change order preview uses only the current answer for each line.
- A line that the newer message leaves out keeps its earlier answer.
- A review and a new answer for the same PO take the same lock, so an answer can never be approved after it was replaced.
- This applies to XML acknowledgments. Plain JSON replies for the same order do not replace each other.

### Which codes are documented

Every code we accept is in the code lists on Oracle's [Acknowledgment Codes](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26d/facmm/acknowledgment-codes-0.html) page. None is our own.

| Level | List name on that page | Codes | We treat it as |
|---|---|---|---|
| Header | orderAccept | ACCEPT, AT, AC, AD, AE, AH, AK, AP | see each line |
| Header | orderReject | REJECT, RD, RF, RJ, RN, RO, RV | whole PO rejected |
| Header | orderChange | CHANGE, CE | see each line |
| Line | lineAccept | ACCEPT, IA, AA, AC, AR | accepted |
| Line | scheduleAccept | the same, and SP | accepted |
| Line | lineReject | REJECT, IR, RD, RF, RJ, RN, RO, RV, ID, R1 to R8 | rejected |
| Line | scheduleReject | the same, without ID | rejected |
| Line | lineChange | LINECHANGE, IC | new price, quantity or date |
| Line | linePriceChange | PRICECHANGE, IP | new price |
| Line | scheduleQuantityChange | QUANTITYCHANGE, IQ | new quantity |
| Line | scheduleRescheduleChange | RESCHEDULE, DR | new date |
| Line | lineItemChange | ITEMSUBSTITUTION, IS | a person decides |
| Line | lineHoldChange | HOLD, IH, IE, IF, IW | a person decides |
| Line | scheduleBackOrderChange | BACKORDER, IB | a person decides |
| Line | schedulePartialBackOrder | PARTIALBACKORDER, BP | a person decides |

**Our assumptions**, because the documentation does not say:

- `CustomerItemNumber` is the buyer's item number. It is compared with the item on the PO.
- The documented samples use the prefix `n1:` without showing its namespace, so any namespace is accepted. The one in our sample is made up.
- The values directly under `Lines` repeat the original PO line. If they differ from our PO, a person decides.

**Not handled:** split schedules (several dates or quantities per line), splitting a partial backorder, ship dates and Buyer Managed Transport, currencies, unit conversion, fractional quantities, prices with more than 2 decimals, supplier-specific codes, and PO revisions. Dates are used as written, without time zone conversion.

Field names, code lists and rules come from these pages: [message definition](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26d/facmm/oracle-b2b-purchase-order-acknowledgment-inbound-transformation-v2.html), [codes](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26d/facmm/acknowledgment-codes-0.html), [skipped messages](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26d/facmm/skip-messages-0.html), [use cases](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26d/facmm/common-use-cases-for-acknowledge-purchase-order-0.html), [accept with date changes](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26d/facmm/accept-a-purchase-order-with-date-changes.html), [line](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26d/facmm/line-changes-0.html), [price](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26d/facmm/price-change-0.html), [quantity](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26d/facmm/quantity-change-0.html) and [date](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26d/facmm/date-reschedule-0.html) changes, [backorder](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26d/facmm/backorder-0.html), [partial backorder](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26d/facmm/partial-backorder-0.html), [item substitution](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26d/facmm/item-substitution-0.html).

## How it works

```mermaid
flowchart LR
    S[Supplier systems] -->|JSON reply or XML acknowledgment| API[FastAPI]
    M[Manager] --> UI[React dashboard]
    UI --> API
    API -->|English rule, once| LLM[Ollama or AWS Bedrock]
    API -->|commit, then answer| DB[(PostgreSQL)]
    W[Worker x N] -->|claim a reply, save its decision| DB
```

1. **Receive.** A reply is committed to Postgres before the API says "accepted". A repeated `message_id` changes nothing.
2. **Compare.** Quantity, unit price, delivery date and item, using exact decimals.
3. **Decide.** Active rules give `auto_accept`, `reject` or `human_approval`.
4. **Record.** The decision, its audit row and the new status are saved in one transaction.
5. **Retry.** At most 3 attempts, then the reply goes to a failed list with a retry button.

Postgres is also the queue. There is no Kafka, Redis or Celery.

## Screenshots

All data shown is fake.

**Home page:** what the supplier changed, and the guided demo.

![The home page: a question, the changed purchase order and the guided demo](docs/screenshots/home.png)

**Rules:** the English text, what the JSON really does, and a dry run on stored replies.

![A rule with its plain English summary and dry run](docs/screenshots/rules.png)

**Approval queue:** order and reply side by side.

![Approval queue with differences highlighted](docs/screenshots/queue.png)

**Audit log:** which rule and version decided each reply.

![Audit log](docs/screenshots/audit.png)

**Purchase order:** the newest answer for each line, the change order preview, and the raw XML next to what was read from it.

![Purchase order page](docs/screenshots/purchase-order.png)

More: [every demo step and page, desktop](docs/screenshots/desktop) and [phone](docs/screenshots/mobile).

## Try the demo

You need Docker, and [Ollama](https://ollama.com) with the model (`ollama pull qwen3:8b`).

```bash
git clone https://github.com/Goyamjain06/orderrelay.git
cd orderrelay
cp .env.example .env      # then change the password
docker compose -f docker-compose.yml -f docker-compose.demo.yml up -d --build --wait db api worker web
```

Open **http://localhost:3001** and click **Run the demo**. Six steps on one page lead from the supplier's XML to the change order preview.

The dry run in step 3 uses 1,000 past replies, labelled "synthetic history". They come from the fake data generator with the fixed seed 42 and are not tuned to the rule. They are stored as already handled by a "Synthetic reviewer", so they stay out of the approval queue. The counts on the page come from the real dry run: of the 426 accepted replies, 300 match their order exactly and 126 have a change that the rule allows.

The demo has its own database. **Reset demo** brings the sample data back. It exists only in demo mode, and demo mode refuses to start on a database whose name does not end in `_demo`. The demo also resets whenever it starts. If someone else used it in the last 5 minutes, it warns before resetting.

The [live demo](https://orderrelay-demo.onrender.com) runs on Render's free plan ([how it is hosted](docs/deploy-render.md)). It runs Postgres, the API and the worker in one container and loses its data at every restart. **That is for a throwaway demo and is not a production setup.** Everywhere else, including the benchmarks, Postgres is a separate service. It has no language model: it replays real `qwen3:8b` answers for five example rules, labelled as recorded, and says so for any other text.

## Run the real app

From the same folder:

```bash
docker compose up -d --build --wait db api worker web
docker compose run --rm api python -m app.fake_data --count 1000 --seed 42
```

Open the dashboard at **http://localhost:3000**. The API docs are at http://localhost:8000/docs.

No rule is active at first, so all 1,000 replies wait for a person. To see automatic decisions:

1. Open **Rules**. "Exact match" is ready as a draft. Click **Dry run**, type your name, then **Approve** and **Activate**. For a rule that you write yourself, the approval needs a different name.
2. Load new replies. A rule affects only replies decided after it was activated.

```bash
docker compose run --rm api python -m app.fake_data --count 1000 --seed 7
```

To send the sample purchase order and the supplier's answer, with dates relative to today:

```bash
docker compose run --rm -T api python -m app.sample order | curl -H "Content-Type: application/json" --data-binary @- http://localhost:8000/purchase-orders
docker compose run --rm -T api python -m app.sample xml | curl -H "X-Message-ID: ACK-1" -H "Content-Type: application/xml" --data-binary @- http://localhost:8000/acknowledgments
```

Then open **Purchase orders**.

To write your own rules, get the model first:

```bash
ollama pull qwen3:8b
```

Useful commands:

```bash
docker compose run --rm --build tests                   # all tests, on real Postgres
docker compose up -d --scale worker=2 worker            # two workers
docker compose logs -f worker                           # live decisions
docker compose run --rm api python -m app.convert "Reject anything over 20 days late"   # try a rule, save nothing
```

Settings are explained in [.env.example](.env.example).

## Measured results

Every number here comes from the raw files in [benchmarks/results](benchmarks/results). The speed, duplicate and crash tests were run again after XML acknowledgments were added. They were not repeated after newer answers began to replace older ones, because the JSON receive and worker code did not change. They send JSON replies; the XML endpoint itself has not been benchmarked.

**Machine:** Apple M4 with 16 GB of memory, macOS 15.5, Docker 29.6.1 with 10 CPUs and 7.75 GiB of memory. **All benchmarks ran on battery power.** The client, API, workers and Postgres shared this one laptop.

### Speed: 10,000 replies

Receiving and processing were **measured separately**: the workers were stopped while the API received, and the API was idle while the workers decided. So these are not end-to-end times. Three rules were active and no language model was loaded. Processing is the median of 3 runs for each number of workers. Receiving is the median of all 6 runs.

| | Median time | Replies per second |
|---|---|---|
| API receives and stores (20 connections) | 9.155 s | 1,092 |
| 1 worker decides | 11.514 s | 869 |
| 2 workers decide | 6.701 s | 1,492 |

`python3 benchmarks/run.py speed`

### Duplicates

All 10,000 messages were sent again: **0 extra replies and 0 extra decisions** (target 0).

### Crash test

The API and two workers were killed with `kill -9` again and again while a client sent 10,000 replies.

| | Result | Target |
|---|---|---|
| Acknowledged messages | 10,000 | |
| Acknowledged but lost | **0** | 0 |
| Decided twice | **0** | 0 |

There were 18 kills: 9 of the API and 9 of a worker. All 18 happened while the client was still sending. The client saw 2,371 failed requests, and 39 messages were acknowledged only after being sent again.

`python3 benchmarks/run.py crash`

### English to JSON: 30 rules

Each model converted each rule once, at temperature 0.

| Model | Correct | Median time per rule |
|---|---|---|
| `qwen3:8b` (default) | **25 of 30** | 3.08 s |
| `qwen3:4b` | 17 of 30 | 2.89 s |

`python3 benchmarks/run.py rules --model qwen3:8b`

**How to read this:** an AI assistant wrote [the 30 rules and their expected answers](benchmarks/english_rules.json), and I reviewed them. The same assistant wrote the prompt. The rules were committed before the prompt was written, no model was run on them before this test, and nothing was changed after seeing the results. A conversion is correct if it makes the same decisions as the expected JSON on test replies around every limit.

<details>
<summary><b>All 5 failures of qwen3:8b</b></summary>

| # | Rule | Expected | Got |
|---|---|---|---|
| 7 | Reject when less than half of the ordered units are available. | reject if **more than** 50% short | reject if **at least** 50% short |
| 9 | Approve automatically if the order comes early, by up to one week. | accept up to 7 days early | asked how many days are allowed |
| 10 | Send it to me if the unit price rises by more than ₹1,000. | send to a **human** | **reject** |
| 11 | Accept a price drop of any size. | accept if the price is lower | also accepts an unchanged price |
| 18 | Accept when the delivery date moves by no more than 2 days in either direction. | two clauses: 2 days late, or 2 days early | one clause that needs both, so only on-time replies match |

</details>

**Would these 5 mistakes accept something they should not?** On the benchmark's own test replies, **none of them auto-accepts a changed reply that it should not**. Rule 11 does wrongly accept one reply, an unchanged one: it matches the order exactly, but the rule only asked for price drops. Rule 9 made no rule at all. This covers these 5 rules, not every rule someone could write. For `qwen3:4b` the claim is false: rule 4 accepts a price increase of exactly 2%, and rule 29 accepts late replies without checking the order total.

`docker compose run --rm -T --no-deps -v ./benchmarks:/benchmarks:ro -e PYTHONPATH=/srv api python /benchmarks/wrong_accepts.py`

<details>
<summary><b>All 13 failures of qwen3:4b</b></summary>

It asked an unnecessary question for 8 clear rules:

| # | Rule |
|---|---|
| 1 | Accept deliveries up to 5 days late if the price and quantity are unchanged. |
| 6 | Accept if at least 95% of the quantity is available. |
| 7 | Reject when less than half of the ordered units are available. |
| 9 | Approve automatically if the order comes early, by up to one week. |
| 11 | Accept a price drop of any size. |
| 16 | Any shortage in quantity needs my approval. |
| 18 | Accept when the delivery date moves by no more than 2 days in either direction. |
| 24 | 3 din tak ki deri chalegi, accept kar do. 10 din se zyada late ho to reject karo. |

It made a wrong rule for 5:

| # | Rule | Expected | Got |
|---|---|---|---|
| 4 | Price increases under 2% are fine, accept them. | less than 2% | up to and including 2% |
| 12 | Accept if it is up to 2 days late and up to 1% more expensive. Both limits apply together. | one clause with both limits | two separate clauses |
| 20 | Cheaper or same price: accept. More than 3 percent costlier: reject. | accept if cheaper or the same | accept only if the same |
| 23 | Accept deliveries less than a week late when the price is no more than ₹100 higher per unit. | one clause with both limits | two separate clauses |
| 29 | Accept up to 4 days late for orders above ₹5 lakh. | ask, because rules cannot see the order total | accept up to 4 days late, ignoring the ₹5 lakh |

</details>

Some mistakes are easy to miss, such as "more than" becoming "at least". That is why every rule is shown back in plain English, dry run and approved by a person before it can decide anything.

## Design decisions

- **The model is used once per rule, never per reply.** The worker does not even load the model code.
- **The model fills in a strict form.** Only fixed fields and operators are allowed, and there is no `eval`. An invalid answer gets one retry, then an error. Nothing invalid is saved.
- **Code writes the plain English summary from the JSON.** The model does not describe its own work.
- **A rule accepts only if one clause covers every difference.** A rule about delay and price cannot accept a reply that is also short on quantity.
- **Doubt goes to a person:** no matching rule, rules that disagree, an unknown order, or a different item (unless a rule rejects that explicitly).
- **Fields work in one direction.** "Up to 3 days late" never matches an early delivery.
- **The dry run uses the worker's own decision code**, together with all other active rules. If the active rules change afterwards, the dry run is stale and must be repeated.
- **`FOR UPDATE SKIP LOCKED` lets workers share the queue.** The row lock is the claim, so there is no "processing" status to clean up after a crash.
- **The author cannot approve their own rule version.** Each version records who wrote it. The API and the page refuse an approval by the same name, ignoring capitals and extra spaces, and the audit log shows both names. A version from before this check has no recorded author and must be written again before it can be approved.
- **History is never edited.** Rules are versioned, and a human review is stored next to the original decision.

## Limitations

- **All data is synthetic.** It has not been tested with real orders or suppliers.
- **There is no login, so names are just typed.** The rule that the author and the approver must differ shows the process. It is not real security: anyone can type a second name. Do not put the real app on the internet. The hosted demo is different: made-up data, limits, and a reset at every start.
- **AWS Bedrock is not tested on real AWS**, only with a mocked client. Ollama is the tested provider.
- **The model makes mistakes**, as shown above.
- **A hard crash does not count as an attempt.** A message that always crashes the worker would be retried for ever.
- Rules can only use the delivery date, unit price, quantity and item. They cannot use the order total, the supplier or a percentage of extra units.
- A human decision is recorded, but no answer is sent to the supplier.

## Project layout

| Path | What is there |
|---|---|
| `backend/app/worker.py` | claims, decides and retries replies |
| `backend/app/decide.py` | the rule engine, a pure function |
| `backend/app/ack_xml.py`, `ack_plan.py` | reads an XML acknowledgment and plans each line |
| `backend/app/ack_api.py`, `change_order.py` | purchase order endpoints and the change order preview |
| `backend/app/rules.py` | the strict rule format |
| `backend/app/convert.py`, `llm.py` | English to JSON, the model providers and the recorded answers |
| `backend/app/rules_api.py`, `dry_run.py` | draft, dry run, approve, activate, deactivate |
| `frontend/` | the React dashboard |
| `benchmarks/` | benchmark scripts, the 30 rules and raw results |
| `backend/app/demo.py`, `demo_guard.py`, `sample.py`, `history.py` | demo mode, its limits, its sample data and the synthetic history |
| `Dockerfile`, `deploy/`, `render.yaml` | the hosted demo in one container, Postgres included (throwaway data only) |
| `backend/app/newest_ack.py`, `why.py` | which answer is current, and the plain reason for each result |
| `samples/` | the sample purchase order, the acknowledgment and its revision, to read |
| `docs/demo-script.md` | a 2-minute demo script |
| `.github/workflows/ci.yml` | runs the backend tests on Postgres and builds the frontend on every push |

## License

[MIT](LICENSE)
