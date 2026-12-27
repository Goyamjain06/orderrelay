# Demo video script (2 minutes)

## Before recording

```bash
docker compose up -d --build --wait db api worker web
docker compose run --rm api python -m app.convert "Reject anything over 20 days late"
```

The last command loads the model into memory, so the conversion on camera is quick. It saves nothing. Start with no active rules. Open http://localhost:3000/#orders and keep a terminal next to it.

Create the purchase order, and prepare this command to send the supplier's XML:

```bash
curl -H "Content-Type: application/json" --data-binary @samples/purchase-order.json http://localhost:8000/purchase-orders

send() { curl -H "X-Message-ID: $1" -H "Content-Type: application/xml" --data-binary @samples/acknowledgment.xml http://localhost:8000/acknowledgments; echo; }
```

## Script

| Time | On screen | Say |
|---|---|---|
| 0:00 | `samples/acknowledgment.xml` in an editor | "This is a supplier's answer to a purchase order with three lines. Line 1 is two days late. Line 2 costs 7 percent more. Line 3 is short and two weeks late. The field names follow Oracle's public documentation for this message." |
| 0:18 | Terminal: `send ACK-1`, then `send ACK-1` again | "The raw message and all its lines are saved in one transaction. The same message again creates nothing." |
| 0:28 | **Purchase orders** page | "Each line is compared by itself. No rule is active yet, so every line waits for a person." |
| 0:38 | **Rules**. Type "Accept delays up to 3 days if the price is the same. Send price increases above 5% for approval. Reject delays of more than 10 days." Click **Convert to a draft** | "A manager writes the rule in English. A local language model turns it into JSON, once. Code writes this summary from the JSON, so a misunderstanding is visible." |
| 0:58 | Click **Dry run**, point at the counts | "The dry run tries the rule on the stored lines and writes no decisions: one accept, one reject, one approval." |
| 1:08 | Type a name, **Approve**, then **Activate** | "Only an approved rule can be active. From here plain Python decides, without the model." |
| 1:16 | Terminal: `send ACK-2`. Then **Purchase orders** | "The supplier answers again under a new message ID. Now one PO has three results: accepted, needs approval, rejected. Each shows its reason and rule version. The earlier answer keeps its old decisions." |
| 1:34 | Point at the change order | "For the accepted change, this is the change order an ERP would need. It is a preview. Nothing is connected to an ERP." |
| 1:42 | **Audit log** | "Every decision keeps the rule, its version and the differences it saw." |
| 1:50 | README, "Where this fits" | "ERPs already have tolerance rules and approval workflows. This explores plain English rules, a dry run and an audit trail on top. Split schedules and other cases are not handled, and the README lists them." |

The crash test is a good extra if there is time: `python3 benchmarks/run.py crash`.
