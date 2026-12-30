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
| 0:00 | Home page | "You ordered three items. The supplier changed all three: five days late, 7 percent dearer, and 20 units short and two weeks late. Accept, reject, or ask a human?" |
| 0:14 | **Run the demo**. Point at the XML, then the lines beside it. Click **Receive this message** | "This is the supplier's XML. The field names follow Oracle's public documentation. The message and all its lines are saved in one transaction. There is no rule yet, so everything waits for a person." |
| 0:32 | **English rule**. Keep the name "Demo author". Click **Convert to a rule** | "A manager writes the rule in plain English. A local language model turns it into a strict rule, once. Code writes this summary from the result, so a misunderstanding is visible." |
| 0:52 | **Dry run** | "Before it decides anything, a dry run tries it on 1,000 past replies. They are synthetic, made with a fixed seed. 426 of them would no longer need a person: 300 matched the order exactly, and 126 had a change the rule allows. None is rejected, because none is more than 10 days late." |
| 1:04 | **Activate**. Keep the name "Demo manager" | "Someone other than the author has to approve it. Only an approved rule can be active. From here plain code decides, without the model." |
| 1:14 | **Results**. Click **Receive the revised answer** | "The supplier sends a revised answer. The laptops are now two days late instead of five. One order, three results, each with its reason and rule version. The older answer is superseded, so nobody can approve it by mistake." |
| 1:32 | **Audit and change order**. Click **Approve** on line 2 | "The price rise is mine to decide. I approve it, and it joins the change order an ERP would need. This is a preview, and nothing is connected to an ERP. One accepted by rule, one decided by me, one rejected by rule, all on record." |
| 1:46 | README, "Where this fits" | "ERPs already have tolerance rules and approval workflows. This explores plain English rules, a dry run and an audit trail on top. What it does not handle, such as split schedules, is listed in the README." |
