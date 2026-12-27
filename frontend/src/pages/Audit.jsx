import { useState } from "react";
import { useLoad } from "../api.js";
import { OUTCOMES, time } from "../format.js";
import { Differences, Empty, Loaded, Result } from "../ui.jsx";

const PAGE_SIZE = 25;

export default function Audit() {
  const [outcome, setOutcome] = useState("");
  const [before, setBefore] = useState(null);
  const query = new URLSearchParams({ limit: PAGE_SIZE });
  if (outcome) query.set("outcome", outcome);
  if (before) query.set("before", before);
  const log = useLoad(`/audit-log?${query}`);
  const rows = log.data?.decisions ?? [];
  return (
    <>
      <label className="inline">
        Show
        <select value={outcome} onChange={(e) => { setOutcome(e.target.value); setBefore(null); }}>
          <option value="">All outcomes</option>
          {Object.entries(OUTCOMES).map(([name, { label }]) => <option key={name} value={name}>{label}</option>)}
        </select>
      </label>
      <Loaded state={log} isEmpty={(d) => d.decisions.length === 0} empty={outcome ? "No decisions with this outcome." : <Empty title="No decisions yet">Every decision is kept here for good: the rule and version, the differences it saw, and any human review.</Empty>}>
        {() => (
          <div className="panel">
            <table className="cards">
              <thead>
                <tr><th>Time</th><th>Reply</th><th>Result</th><th>Decided by</th><th>Differences</th><th>Human review</th></tr>
              </thead>
              <tbody>
                {rows.map((d) => (
                  <tr key={d.decision_id}>
                    <td data-label="Time">{time(d.decided_at)}</td>
                    <td className="nowrap" data-label="Reply">{d.message_id}<br /><small>{d.order_id}</small></td>
                    <td data-label="Result"><Result line={d} history /></td>
                    <td data-label="Decided by"><DecidedBy decision={d} /></td>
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
    const clause = decision.matched_rules.find(
      (m) => m.rule_id === decision.rule_id && !m.uncovered_fields?.length);
    return <span>{decision.rule_name} <b>v{decision.rule_version}</b><small className="block">{clause?.clause_id}</small></span>;
  }
  if (decision.matched_rules.length === 0) return <span className="quiet">No rule</span>;
  return (
    <>
      <span className="quiet">No rule alone. Matched:</span>
      {decision.matched_rules.map((m) => (
        <small key={`${m.rule_id}-${m.clause_id}`} className="block">
          rule {m.rule_id} v{m.rule_version}, {m.clause_id}
        </small>
      ))}
    </>
  );
}
