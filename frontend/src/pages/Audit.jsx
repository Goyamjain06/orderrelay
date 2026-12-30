import { Fragment, useState } from "react";
import { useLoad } from "../api.js";
import { OUTCOMES, messageName, number, orderName, people, time } from "../format.js";
import { Differences, Empty, Loaded, Result } from "../ui.jsx";

const PAGE_SIZE = 25;

export default function Audit({ overview }) {
  const [outcome, setOutcome] = useState("");
  const [before, setBefore] = useState(null);
  const [open, setOpen] = useState(null);
  const [history, setHistory] = useState(false);
  const synthetic = overview.data?.history ?? 0; // only the demo has it
  const query = new URLSearchParams({ limit: PAGE_SIZE });
  if (outcome) query.set("outcome", outcome);
  if (history) query.set("history", true);
  if (before) query.set("before", before);
  const log = useLoad(`/audit-log?${query}`);
  const rows = log.data?.decisions ?? [];
  return (
    <>
      <div className="row">
      {synthetic > 0 && (
        <label className="inline">
          Replies
          <select value={history ? "history" : ""} onChange={(e) => { setHistory(e.target.value !== ""); setBefore(null); }}>
            <option value="">PO-7001</option>
            <option value="history">Synthetic history ({number(synthetic)})</option>
          </select>
        </label>
      )}
      <label className="inline">
        Show
        <select value={outcome} onChange={(e) => { setOutcome(e.target.value); setBefore(null); }}>
          <option value="">All outcomes</option>
          {Object.entries(OUTCOMES).map(([name, { label }]) => <option key={name} value={name}>{label}</option>)}
        </select>
      </label>
      </div>
      <Loaded state={log} isEmpty={(d) => d.decisions.length === 0} empty={outcome ? "No decisions with this outcome." : <Empty title="No decisions yet">Every decision is kept here for good: the rule and version, the differences it saw, and any human review.</Empty>}>
        {() => (
          <div className="panel">
            <table className="cards">
              <thead>
                <tr><th>Time</th><th>Reply</th><th>Result</th><th>Decided by</th><th>Differences</th><th>Human review</th></tr>
              </thead>
              <tbody>
                {rows.map((d) => (
                  <Fragment key={d.decision_id}>
                  <tr className={open === d.decision_id ? "opened" : undefined}>
                    <td data-label="Time">{time(d.decided_at)}</td>
                    <td className="nowrap" data-label="Reply">{orderName(d.order_id)}<small className="block">{messageName(d)}</small></td>
                    <td data-label="Result"><Result line={d} history /></td>
                    <td data-label="Decided by">
                      <DecidedBy decision={d} />
                      <button className="link" aria-expanded={open === d.decision_id}
                        onClick={() => setOpen(open === d.decision_id ? null : d.decision_id)}>
                        {open === d.decision_id ? "Hide details" : "Details"}
                      </button>
                    </td>
                    <td data-label="Differences"><Differences value={d.differences} /></td>
                    <td data-label="Human review">
                      {d.review ? (
                        <>
                          {d.review.action === "approve" ? "Approved" : "Rejected"} by {d.review.reviewer}
                          {d.review.note && <><br /><small>{d.review.note}</small></>}
                        </>
                      ) : d.superseded ? <>Superseded by {d.replaced_by}</> : d.outcome === "human_approval" ? <span className="quiet">Waiting</span> : "–"}
                    </td>
                  </tr>
                  {open === d.decision_id && <tr className="detail"><td colSpan={6}><Details decision={d} /></td></tr>}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Loaded>
      <div className="row">
        {before && <button onClick={() => setBefore(null)}>Newest</button>}
        {rows.length === PAGE_SIZE && <button onClick={() => setBefore(rows.at(-1).decision_id)}>Older</button>}
      </div>
    </>
  );
}

function DecidedBy({ decision }) {
  if (decision.rule_id) {
    return (
      <span className="block">
        {decision.rule_name} <b>v{decision.rule_version}</b>
        <small className="block">{people(decision.rule_people)}</small>
      </span>
    );
  }
  return <span className="block quiet">{decision.matched_rules.length ? "No rule alone" : "No rule"}</span>;
}

/** The stored audit row itself, for someone who has to check it. */
function Details({ decision }) {
  const { matched_rules: matched, differences } = decision;
  return (
    <div className="columns">
      <div>
        <h3>Clauses that matched</h3>
        {matched.length === 0 && <p className="quiet">None</p>}
        {matched.map((m) => (
          <p key={`${m.rule_id}-${m.clause_id}`}>
            <code>{m.clause_id}</code>
            <small className="block">
              rule ID {m.rule_id}, version {m.rule_version}: {OUTCOMES[m.outcome].label}
              {m.uncovered_fields?.length > 0 && `, but says nothing about ${m.uncovered_fields.join(", ")}`}
              <br />{people(m)}
            </small>
          </p>
        ))}
      </div>
      <div>
        <h3>Differences as stored</h3>
        <pre>{JSON.stringify(differences, null, 2)}</pre>
      </div>
    </div>
  );
}
