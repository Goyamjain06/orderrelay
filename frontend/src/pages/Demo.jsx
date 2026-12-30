import { useEffect, useRef, useState } from "react";
import { request, sendXml, useAction, useLoad, useName } from "../api.js";
import { OUTCOMES, number, orderName, people, sameName, time } from "../format.js";
import { CODE_LINK, RESULTS_LINK } from "../results.js";
import { ChangeOrder, Cost, Differences, ErrorNote, Examples, LineTable, Loaded, NameField, Outcome, Result, SameNameNote, StartDemo, recordedLabel } from "../ui.jsx";
import { Xml } from "../xml.jsx";
import { Samples } from "./Rules.jsx";

export const STEPS = ["Message", "English rule", "Dry run", "Activate", "Results", "Audit and change order"];

/** Every step uses the same API as the real app. Progress is read from the
    server, so "Continue" after a reload goes on where you were. */
export default function Demo({ sample, overview, onReset, onLeave }) {
  const po = useLoad(`/purchase-orders/${sample.po_number}`, 2);
  const rules = useLoad("/rules");
  const reload = () => Promise.all([po.reload(), rules.reload(), overview.reload()]);
  if (!po.data || !rules.data) {
    return <Loaded state={po.data ? rules : po}>{() => null}</Loaded>;
  }
  return <Steps sample={sample} po={po.data} rules={rules.data} reload={reload} onReset={onReset} onLeave={onLeave}
    problem={po.error ?? rules.error} />;
}

function Steps({ sample, po, rules, reload, onReset, onLeave, problem }) {
  const versions = rules.filter((r) => r.name === sample.rule.name);
  const newest = versions.at(-1);
  const rule = ["draft", "approved", "active"].includes(newest?.status) ? newest : null;
  const active = rule?.status === "active";
  const latest = po.messages[0];
  const done = [
    Boolean(latest),
    Boolean(rule),
    Boolean(active || (rule?.dry_run_at && !rule.dry_run_is_stale)),
    active,
    Boolean(active && latest && latest.received_at > rule.approved_at),
  ];
  const reached = done.includes(false) ? done.indexOf(false) : STEPS.length - 1;
  const [chosen, setStep] = useState(reached);
  const step = Math.min(chosen, reached);
  // Another visitor, or a restart of the server, can clear the shared demo.
  const [cleared, setCleared] = useState(false);
  const before = useRef(null);
  useEffect(() => {
    if (before.current && !latest) {
      setStep(0);
      setCleared(before.current !== "mine");
      onReset();
    }
    if (latest) setCleared(false);
    before.current = latest ? "seen" : null;
  }, [latest?.id]);

  const startAgain = async () => {
    before.current = before.current && "mine";
    await reload();
    onReset();
    setStep(0);
    setCleared(false);
  };
  const props = { sample, po, rule, ruleId: newest?.rule_id, latest, reload, done: done[step] };
  const Panel = [Message, Rule, Test, Activate, Results, Audit][step];
  return (
    <>
      <div className="row between">
        <h1>Demo: step {step + 1} of {STEPS.length}</h1>
        <div className="row">
          <button onClick={onLeave}>Introduction</button>
          <StartDemo onReady={startAgain}>Reset demo</StartDemo>
        </div>
      </div>
      <ol className="progress" style={{ "--done": `${(step / (STEPS.length - 1)) * 100}%` }}>
        {STEPS.map((name, index) => (
          <li key={name} className={index < step ? "done" : undefined}>
            <button disabled={index > reached} aria-current={index === step ? "step" : undefined}
              onClick={() => setStep(index)}>
              <span>{index < step ? "✓" : index + 1}</span><em>{name}</em>
            </button>
          </li>
        ))}
      </ol>
      <ErrorNote>{problem}</ErrorNote>
      {cleared && <p className="note question" role="status">Someone else started this shared demo again, or the server restarted. So it is back at the first step.</p>}
      <div className="panel step">
        <Panel key={step} {...props} />
        <div className="row between nav">
          {step > 0 ? <button onClick={() => setStep(step - 1)}>Back</button> : <span />}
          {step < STEPS.length - 1 && done[step] && (
            <button className="main" onClick={() => setStep(step + 1)}>Next: {STEPS[step + 1]}</button>
          )}
        </div>
      </div>
      <p className="quiet">All data here is made up. Every visitor shares this demo, so do not type anything private.</p>
    </>
  );
}

const nextId = (po) => `ACK-${po.messages.length + 1}`;

function Message({ sample, po, latest, reload, done }) {
  const { busy, error, run } = useAction();
  const receive = () => run(async () => {
    await sendXml(nextId(po), sample.xml);
    await reload();
  });
  return (
    <>
      <h2>The supplier answers your purchase order</h2>
      <p>One XML message, three lines, three different changes. The field names follow Oracle's public documentation for purchase order acknowledgments.</p>
      <div className="split">
        <div><h3>Raw XML from the supplier, <mark>changed values</mark> marked</h3><Xml text={sample.xml} lines={sample.lines} /></div>
        <div>
          <h3>What we read from it</h3>
          <LineTable ordered={sample.ordered} lines={done ? latest.lines : sample.lines} results={done} />
        </div>
      </div>
      <ErrorNote>{error}</ErrorNote>
      {done ? <p className="note good">Received. Until a rule covers them, all changes wait for a person. Let's write one.</p>
        : <button className="main" disabled={busy} onClick={receive}>Receive this message</button>}
    </>
  );
}

function Rule({ sample, rule, ruleId, reload }) {
  const [english, setEnglish] = useState(rule?.source_text ?? sample.rule.text);
  const [author, setAuthor] = useName("Demo author", "author");
  const [question, setQuestion] = useState(null);
  const { busy, error, run } = useAction();
  const convert = () => run(async () => {
    setQuestion(null);
    const result = await request(ruleId ? `/rules/${ruleId}/versions` : "/rules",
      { text: english, written_by: author, ...(!ruleId && { name: sample.rule.name }) });
    if (result.result === "clarification") setQuestion(result.message);
    else await reload();
  });
  return (
    <>
      <h2>Write a rule in plain English</h2>
      <p>A language model turns it into a strict rule once. It never sees the suppliers' messages.</p>
      <Examples recorded={sample.recorded} chosen={english} onPick={setEnglish} />
      <textarea rows={3} maxLength={2000} value={english} aria-label="Rule in English"
        onChange={(e) => setEnglish(e.target.value)} />
      <div className="row">
        <NameField label="Written by" value={author} onChange={setAuthor} />
        <button className={rule ? undefined : "main"} disabled={busy || !english.trim() || !author.trim()} onClick={convert}>
          {busy ? "Converting…" : rule ? "Convert again" : "Convert to a rule"}
        </button>
        {busy && !sample.recorded && <span className="quiet" role="status">The first conversion can take up to a minute.</span>}
      </div>
      {question && <div className="note question" role="status"><span><b>The model asks. Nothing was saved.</b><br />{question}{sample.recorded && <small className="block">{recordedLabel(sample.recorded)}</small>}</span></div>}
      <ErrorNote>{error}</ErrorNote>
      {rule && !busy && (
        <>
          <h3>What the rule really does (version {rule.version}, written by {rule.written_by})</h3>
          {sample.recorded && <p><span className="tag">{recordedLabel(sample.recorded)}</span></p>}
          <ul>{rule.plain_english.map((line) => <li key={line}>{line}</li>)}</ul>
          <p className="quiet">Code writes this summary from the rule itself, so you can spot a misunderstanding.</p>
          <details><summary>Show the rule as JSON</summary><pre>{JSON.stringify(rule.definition, null, 2)}</pre></details>
        </>
      )}
    </>
  );
}

function Test({ rule, reload, done }) {
  const { busy, error, run } = useAction();
  const test = () => run(async () => {
    await request(`/rules/${rule.rule_id}/versions/${rule.version}/dry-run?history=true`, {});
    await reload();
  });
  return (
    <>
      <h2>Try the rule before it decides anything</h2>
      <p>
        A dry run applies the rule to 1,000 past replies and saves no decisions.{" "}
        <span className="tag">Synthetic history</span> These replies are made up, and a person handled each one.
      </p>
      <ErrorNote>{error}</ErrorNote>
      {!done && <button className="main" disabled={busy} onClick={test}>{busy ? "Testing 1,000 replies…" : "Run the dry run"}</button>}
      {rule.dry_run_summary && done && <Effect summary={rule.dry_run_summary} />}
    </>
  );
}

/** What the rule would have done, straight from the dry run's own counts. */
function Effect({ summary }) {
  const { accepted, counts, total, changes, samples } = summary;
  const saved = changes.filter((c) => c.from === "human_approval").reduce((sum, c) => sum + c.count, 0);
  return (
    <section className="effect">
      <p className="headline"><b>{number(saved)}</b> of {number(total)} past replies would no longer need a person</p>
      <p>
        <b>{number(accepted.exact)}</b> matched the order exactly.{" "}
        <b>{number(accepted.changed)}</b> had a change that the rule allows.
      </p>
      <div className="bar" aria-hidden="true">
        {Object.keys(OUTCOMES).map((name) => counts[name] > 0 && (
          <span key={name} className={name} style={{ flexGrow: counts[name] }} />
        ))}
      </div>
      <div className="tiles">
        {Object.keys(OUTCOMES).map((name) => (
          <div key={name} className="tile"><Outcome value={name} /><b>{number(counts[name])}</b></div>
        ))}
      </div>
      <h3>A few from each group</h3>
      <Samples samples={samples} />
    </section>
  );
}

function Activate({ rule, reload, done }) {
  const [name, setName] = useName("Demo manager");
  const { busy, error, run } = useAction();
  const path = `/rules/${rule.rule_id}/versions/${rule.version}`;
  const own = rule.status === "draft" && sameName(rule.written_by, name);
  const activate = () => run(async () => {
    try {
      if (rule.status === "draft") await request(`${path}/approve`, { approved_by: name });
      await request(`${path}/activate`, {});
    } finally {
      await reload();
    }
  });
  return (
    <>
      <h2>Someone else approves it</h2>
      <p>{rule.written_by} wrote this rule, so the approval needs a different name. Only an approved rule can be active. From then on plain code decides, without the language model.</p>
      <ul>{rule.plain_english.map((line) => <li key={line}>{line}</li>)}</ul>
      <ErrorNote>{error}</ErrorNote>
      {done ? <p className="note good">Rule v{rule.version} is active, {people(rule)}.</p> : (
        <>
          {own && <SameNameNote author={rule.written_by} />}
          <div className="row">
            <NameField label="Approved by" value={name} onChange={setName} />
            <button className="main" disabled={busy || !name.trim() || own} onClick={activate}>Approve and activate</button>
          </div>
        </>
      )}
    </>
  );
}

function Results({ sample, po, latest, reload, done }) {
  const { busy, error, run } = useAction();
  const receive = () => run(async () => {
    await sendXml(nextId(po), sample.revised.xml);
    await reload();
  });
  return (
    <>
      <h2>One order, a result for every line</h2>
      <p>The supplier sends a revised answer. The new rule decides it, and the older answer is superseded.</p>
      <ErrorNote>{error}</ErrorNote>
      {!done ? <button className="main" disabled={busy} onClick={receive}>Receive the revised answer</button> : (
        <>
          <LineTable ordered={po.lines} lines={latest.lines} earlier={po.messages[1]?.lines} />
          <p className="quiet">{latest.message_id} is now the current answer. {po.messages[1]?.message_id} is superseded and has left the approval queue.</p>
        </>
      )}
    </>
  );
}

function Audit({ po, latest, reload }) {
  const log = useLoad("/audit-log?limit=100", 3);
  const { lines } = latest;
  const decided = lines.every((l) => l.outcome);
  const waiting = lines.filter((l) => l.outcome === "human_approval" && !l.action);
  const added = lines.filter((l) => l.action === "approve").map((l) => l.line_number);
  const reviewed = () => Promise.all([reload(), log.reload()]);
  return (
    <>
      <h2>Every decision is on record, and accepted changes become a change order</h2>
      <div className="split">
        <div>
          <h3>Audit log for {latest.message_id}</h3>
          <Loaded state={log}>
            {(data) => data.decisions.filter((d) => d.message_id.startsWith(`${latest.message_id}#`)).reverse().map((d) => (
              <div key={d.decision_id} className="entry">
                <Result line={{ ...d, ...d.review }} history />
                <small className="block">{orderName(d.order_id)}, {time(d.decided_at)}{d.rule_name && `, rule “${d.rule_name}” version ${d.rule_version}, ${people(d.rule_people)}`}</small>
                <Differences value={d.differences} />
                <Cost value={d.cost_impact} />
                {d.outcome === "human_approval" && !d.review && !d.superseded && <Review decision={d} onDone={reviewed} />}
              </div>
            ))}
          </Loaded>
        </div>
        {po.change_order ? <ChangeOrder value={po.change_order} added={added} />
          : <p className="quiet">{decided ? "No accepted line changes the order, so no change order is needed." : "Being checked…"}</p>}
      </div>
      {decided && waiting.length === 0 && <Summary lines={lines} />}
    </>
  );
}

function Review({ decision, onDone }) {
  const [name, setName] = useName("Demo manager");
  const { busy, error, run } = useAction();
  const review = (action) => run(async () => {
    try {
      await request(`/decisions/${decision.decision_id}/review`, { action, reviewer: name });
    } finally {
      await onDone();
    }
  });
  return (
    <div className="review">
      <b>This one is yours to decide.</b>
      <div className="row">
        <input value={name} maxLength={200} onChange={(e) => setName(e.target.value)} placeholder="Your name" aria-label="Your name" />
        <button className="good" disabled={busy || !name.trim()} onClick={() => review("approve")}>Approve</button>
        <button className="bad" disabled={busy || !name.trim()} onClick={() => review("reject")}>Reject</button>
      </div>
      <ErrorNote>{error}</ErrorNote>
    </div>
  );
}

function Summary({ lines }) {
  const parts = [
    [lines.filter((l) => l.outcome === "auto_accept").length, "accepted by rule"],
    [lines.filter((l) => l.action).length, "decided by you"],
    [lines.filter((l) => l.outcome === "reject").length, "rejected by rule"],
  ].filter(([count]) => count > 0).map(([count, what]) => `${count} ${what}`);
  return (
    <section className="summary" role="status">
      <p className="headline">{parts.join(", ")}, all on record.</p>
      <div className="row">
        <a className="button main" href={CODE_LINK}>View the code</a>
        <a className="button" href={RESULTS_LINK}>See the test results</a>
      </div>
    </section>
  );
}
