# Demo video script (2 minutes)

## Before recording

```bash
docker compose -f docker-compose.yml -f docker-compose.demo.yml up -d --build --wait db api worker web
docker compose run --rm api python -m app.convert "Reject anything over 20 days late"
```

The last command loads the model into memory, so the conversion on camera is quick. It saves nothing. Open http://localhost:3001 and click **Reset demo**. No terminal is needed while recording.

## Script

| Time | On screen | Say |
|---|---|---|
| 0:00 | Home page | "You ordered three items. The supplier changed all three: two days late, 7 percent dearer, and 20 units short and two weeks late. Accept, reject, or ask a human?" |
| 0:14 | **Run the demo**. Point at the XML, then the lines beside it. Click **Receive this message** | "This is the supplier's XML. The field names follow Oracle's public documentation. The message and all its lines are saved in one transaction. There is no rule yet, so everything waits for a person." |
| 0:32 | **English rule**. Click **Convert to a rule** | "A manager writes the rule in plain English. A local language model turns it into a strict rule, once. Code writes this summary from the result, so a misunderstanding is visible." |
| 0:52 | **Dry run** | "The dry run tries it on the stored lines and decides nothing: one accept, one reject, one for a person." |
| 1:04 | **Activate**. Type a name | "Only an approved rule can be active. From here plain code decides, without the model." |
| 1:14 | **Results**. Click **Receive the supplier's new message** | "The supplier answers again. One order, three results, each with its reason and rule version. The older answer is superseded, so nobody can approve it by mistake." |
| 1:32 | **Audit and change order** | "Every decision is on record. For the accepted change, this is the change order an ERP would need. It is a preview, and nothing is connected to an ERP." |
| 1:46 | README, "Where this fits" | "ERPs already have tolerance rules and approval workflows. This explores plain English rules, a dry run and an audit trail on top. What it does not handle, such as split schedules, is listed in the README." |
