import { useState } from "react";
import { request, useAction, useLoad, useName } from "../api.js";
import { OUTCOMES, messageName, number, orderName, sameName, time } from "../format.js";
import { Differences, Empty, ErrorNote, Examples, Loaded, NameField, Outcome, SameNameNote, recordedLabel } from "../ui.jsx";

export default function Rules() {
  const rules = useLoad("/rules");
  const recorded = useLoad("/sample").data?.recorded;
  return (
    <>
      <Writer recorded={recorded} onSaved={rules.reload} />
      <Loaded state={rules} isEmpty={(d) => d.length === 0} empty={<Empty title="No rules yet">Write one above in plain English. It decides nothing until you have tested, approved and activated it.</Empty>}>
        {(versions) =>
          Object.values(Object.groupBy(versions, (v) => v.rule_id))
            .reverse()
            .map((list) => <Rule key={list[0].rule_id} versions={list} recorded={recorded} reload={rules.reload} />)}
      </Loaded>
    </>
  );
}

/** Write English. With a ruleId it adds a new version of that rule. */
function Writer({ ruleId, recorded, onSaved }) {
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const [author, setAuthor] = useName("", "author");
  const [question, setQuestion] = useState(null);
  const { busy, error, run } = useAction();

  const convert = (event) => {
    event.preventDefault();
    setQuestion(null);
    run(async () => {
      const result = await request(ruleId ? `/rules/${ruleId}/versions` : "/rules",
        { text, written_by: author, ...(!ruleId && { name }) });
      if (result.result === "clarification") {
        setQuestion(result.message);
      } else {
        setName("");
        setText("");
        onSaved();
      }
    });
  };
  return (
    <form className="panel" onSubmit={convert}>
      <h2>{ruleId ? "Write a new version" : "Write a rule in English"}</h2>
      {!ruleId && (
        <input required maxLength={200} value={name} onChange={(e) => setName(e.target.value)}
          placeholder="Name, e.g. Small delays" aria-label="Rule name" />
      )}
      <Examples recorded={recorded} chosen={text} onPick={setText} />
      <textarea required maxLength={2000} rows={3} value={text} onChange={(e) => setText(e.target.value)}
        aria-label="Rule in English"
        placeholder="Accept delays up to 3 days if the price is the same. Send anything above a 5% price increase for approval." />
      <div className="row">
        <NameField label="Written by" value={author} onChange={setAuthor} />
        <button className="main" disabled={busy || !author.trim()}>{busy ? "Converting…" : "Convert to a draft"}</button>
        {busy && !recorded && <span className="quiet" role="status">The first conversion can take up to a minute.</span>}
      </div>
      {question && (
        <div className="note question" role="status">
          <span><b>Please make it clearer. Nothing was saved.</b><br />{question}{recorded && <small className="block">{recordedLabel(recorded)}</small>}</span>
        </div>
      )}
      <ErrorNote>{error}</ErrorNote>
    </form>
  );
}

function Rule({ versions, recorded, reload }) {
  const [editing, setEditing] = useState(false);
  // Show the active version and the newest one; the rest is history.
  const newest = versions.at(-1);
  const shown = versions.filter((v) => v.status === "active" || v === newest).reverse();
  const history = versions.filter((v) => !shown.includes(v)).reverse();
  return (
    <section className="panel">
      <div className="row between">
        <h2>{newest.name}</h2>
        <button onClick={() => setEditing(!editing)}>{editing ? "Cancel" : "Edit"}</button>
      </div>
      {editing && (
        <Writer ruleId={newest.rule_id} recorded={recorded} onSaved={() => { setEditing(false); reload(); }} />
      )}
      {shown.map((v) => <Version key={v.version} rule={v} reload={reload} />)}
      {history.length > 0 && (
        <details>
          <summary>{history.length} older {history.length === 1 ? "version" : "versions"}</summary>
          {history.map((v) => <Version key={v.version} rule={v} reload={reload} />)}
        </details>
      )}
    </section>
  );
}

function Version({ rule, reload }) {
  return (
    <div className="version">
      <div className="row">
        <b>Version {rule.version}</b>
        <span className={`status ${rule.status}`}>{rule.status}</span>
        <span className="quiet">{rule.written_by ? `Written by ${rule.written_by}` : "Author not recorded"}</span>
        {rule.approved_by && <span className="quiet">Approved by {rule.approved_by}, {time(rule.approved_at)}</span>}
      </div>
      <div className="columns">
        <div>
          <h3>What was written</h3>
          <p>{rule.source_text}</p>
          {rule.llm_model && <p className="quiet">{rule.llm_provider === "recorded" ? `Recorded output from ${rule.llm_model}` : `Converted by ${rule.llm_provider} / ${rule.llm_model}`}</p>}
        </div>
        <div>
          <h3>What the rule really does</h3>
          <ul>{rule.plain_english.map((line) => <li key={line}>{line}</li>)}</ul>
          <details>
            <summary>JSON</summary>
            <pre>{JSON.stringify(rule.definition, null, 2)}</pre>
          </details>
        </div>
      </div>
      {rule.deactivated_by && (
        <p className="note">Switched off by {rule.deactivated_by}, {time(rule.deactivated_at)}: {rule.deactivation_reason}</p>
      )}
      {rule.dry_run_summary && <DryRun summary={rule.dry_run_summary} at={rule.dry_run_at} open={rule.status === "draft"} />}
      <Steps rule={rule} reload={reload} />
    </div>
  );
}

/** Only the buttons that are allowed now. The API checks the order again. */
function Steps({ rule, reload }) {
  const [name, setName] = useName();
  const [reason, setReason] = useState("");
  const { busy, error, run } = useAction();
  const { status, dry_run_is_stale: stale } = rule;
  const tested = rule.dry_run_at && !stale;
  const author = rule.written_by;
  const own = author && sameName(author, name);

  const send = (step, body = {}) => run(async () => {
    try {
      await request(`/rules/${rule.rule_id}/versions/${rule.version}/${step}`, body);
    } finally {
      reload(); // also after an error: someone else may have changed the rule
    }
  });
  if (status === "retired" || status === "rejected") return null;
  return (
    <>
      {stale && <p className="note question">The active rules changed after this dry run. Run it again.</p>}
      {status === "draft" && !author && <p className="note question">Nobody recorded who wrote this version, so it cannot be approved. Use Edit to write it again.</p>}
      {status === "draft" && tested && own && <SameNameNote author={author} />}
      <ErrorNote>{error}</ErrorNote>
      <div className="row">
        {status !== "active" && (
          <button className={tested ? undefined : "main"} disabled={busy} onClick={() => send("dry-run")}>
            {rule.dry_run_at ? "Repeat dry run" : "Dry run"}
          </button>
        )}
        {status === "draft" && tested && author && (
          <>
            <NameField label="Approved by" value={name} onChange={setName} />
            <button className="main" disabled={busy || !name.trim() || own}
              onClick={() => send("approve", { approved_by: name })}>Approve</button>
          </>
        )}
        {status === "approved" && tested && (
          <button className="main" disabled={busy} onClick={() => send("activate")}>Activate</button>
        )}
        {status === "active" && (
          <>
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" aria-label="Your name" />
            <input className="grow" value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)}
              placeholder="Why switch it off?" aria-label="Reason" />
            <button className="bad" disabled={busy || !name.trim() || !reason.trim()}
              onClick={() => send("deactivate", { deactivated_by: name, reason })}>Deactivate</button>
          </>
        )}
      </div>
    </>
  );
}

export function DryRun({ summary, at, open }) {
  const { counts, total, changed, changes, samples } = summary;
  return (
    <details className="dryrun" open={open}>
      <summary>
        Dry run on {number(total)} replies: {number(counts.auto_accept)} accept, {number(counts.reject)} reject,{" "}
        {number(counts.human_approval)} approval <span className="quiet">({time(at)})</span>
      </summary>
      <p>
        {changed === 0 ? "No outcome changes compared with the rules active at that time." : (
          <>
            <b>{number(changed)} outcomes change</b> compared with the rules active at that time:{" "}
            {changes.map((c) => `${number(c.count)} from ${OUTCOMES[c.from].label} to ${OUTCOMES[c.to].label}`).join("; ")}.
          </>
        )}
      </p>
      <Samples samples={samples} />
    </details>
  );
}

/** A few replies from each group, with the plain reason. */
export function Samples({ samples }) {
  return (
    <table className="cards">
      <thead><tr><th>Would be</th><th>Sample reply</th><th>Differences</th><th>Why</th><th>Before</th></tr></thead>
      <tbody>
        {Object.keys(OUTCOMES).flatMap((outcome) => samples[outcome].map((s) => (
          <tr key={s.message_id}>
            <td data-label="Would be"><Outcome value={outcome} /></td>
            <td data-label="Sample reply">{orderName(s.order_id)} <small className="block">{messageName(s)}</small></td>
            <td data-label="Differences"><Differences value={s.differences} /></td>
            <td data-label="Why">{s.why.slice(s.why.indexOf(": ") + 2)}</td>
            <td data-label="Before">{OUTCOMES[s.outcome_now].label}</td>
          </tr>
        )))}
      </tbody>
    </table>
  );
}
