import { useState } from "react";
import { request, useAction, useLoad, useName } from "../api.js";
import { day, describe, messageName, money, number, orderName } from "../format.js";
import { Acknowledgments, Cost, Empty, ErrorNote, Loaded, Ordered, Result, reasonsOf } from "../ui.jsx";

const FIELDS = [
  ["item", "Item", (v) => v],
  ["quantity", "Quantity", number],
  ["unit_price", "Unit price", money],
  ["delivery_date", "Delivery", day],
];

export default function Queue({ overview }) {
  const [after, setAfter] = useState(0);
  const queue = useLoad(`/approval-queue?limit=10${after ? `&after=${after}` : ""}`);
  const [name, setName] = useName();

  const reviewed = () => {
    queue.reload();
    overview.reload();
  };
  return (
    <>
      <label className="inline">
        Your name
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Needed to approve or reject" />
      </label>
      <Loaded state={queue} isEmpty={(d) => d.decisions.length === 0}
        empty={after ? "No more replies after this point." : (
          <Empty title="Nothing is waiting for you">When the rules cannot settle a supplier's answer, it waits here for a person to approve or reject.</Empty>
        )}>
        {(data) => (
          <>
            <p className="quiet">{number(data.total)} waiting, oldest first</p>
            {data.decisions.map((decision) => (
              <Card key={decision.decision_id} decision={decision} name={name} onDone={reviewed} />
            ))}
          </>
        )}
      </Loaded>
      <div className="row">
        {after > 0 && <button onClick={() => setAfter(0)}>Back to the oldest</button>}
        {queue.data?.decisions.length === 10 && (
          <button onClick={() => setAfter(queue.data.decisions.at(-1).decision_id)}>Skip these 10</button>
        )}
      </div>
    </>
  );
}

function Card({ decision, name, onDone }) {
  const [note, setNote] = useState("");
  const { busy, error, run } = useAction();
  const { order, reply, differences } = decision;
  const words = describe(differences);
  const compared = differences.compared !== false;

  const review = (action) => run(async () => {
    await request(`/decisions/${decision.decision_id}/review`, {
      action, reviewer: name, note: note.trim() || null,
    });
    onDone();
  });
  return (
    <article className="panel">
      <div className="row between">
        <h2>{orderName(decision.order_id)} <small>{messageName(decision)}</small></h2>
        {decision.rule_name && <span className="quiet">Rule: {decision.rule_name}</span>}
      </div>
      <Result line={decision} />
      {(decision.acknowledgments || decision.cost_impact) && (
        <dl className="facts">
          {decision.acknowledgments && (
            <div><dt>Supplier's reason</dt><dd>{reasonsOf(decision.acknowledgments) || "None given"}</dd></div>
          )}
          {decision.cost_impact && <div><dt>Cost impact</dt><dd><Cost value={decision.cost_impact} /></dd></div>}
        </dl>
      )}
      {compared && <table className="compare">
        <thead><tr><th /><th>Order</th><th>Supplier's reply</th><th>Difference</th></tr></thead>
        <tbody>
          {FIELDS.map(([field, label, show]) => (
            <tr key={field} className={words[field] ? "changed" : undefined}>
              <th>{label}</th>
              <td>{order ? show(order[field]) : "–"}</td>
              <td>{show(reply[field])}</td>
              <td>{words[field] ?? (order ? "same" : "no order found")}</td>
            </tr>
          ))}
        </tbody>
      </table>}
      {!compared && (
        <div className="columns">
          <div><h3>Ordered</h3><Ordered order={order} /></div>
          <div><h3>What the supplier sent</h3><Acknowledgments value={decision.acknowledgments} /></div>
        </div>
      )}
      <ErrorNote>{error}</ErrorNote>
      <div className="row">
        <input className="grow" value={note} maxLength={200} onChange={(e) => setNote(e.target.value)}
          placeholder="Note (optional)" aria-label="Note" />
        <button className="good" disabled={busy || !name.trim()} onClick={() => review("approve")}>Approve</button>
        <button className="bad" disabled={busy || !name.trim()} onClick={() => review("reject")}>Reject</button>
      </div>
    </article>
  );
}
