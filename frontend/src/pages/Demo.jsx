import { useEffect, useRef, useState } from "react";
import { request, sendXml, useAction, useLoad, useName } from "../api.js";
import { orderName, time } from "../format.js";
import { ChangeOrder, Cost, Differences, ErrorNote, Examples, LineTable, Loaded, Result, StartDemo, recordedLabel } from "../ui.jsx";
import { Xml } from "../xml.jsx";
import { DryRun } from "./Rules.jsx";

export const STEPS = ["Message", "English rule", "Dry run", "Activate", "Results", "Audit and change order"];

/** Every step uses the same API as the real app. Progress is read from the
    server, so reloading the page continues where you were. */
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
          {step === STEPS.length - 1 && <a className="button" href="#orders">Open the purchase order</a>}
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
  const [question, setQuestion] = useState(null);
  const { busy, error, run } = useAction();
  const convert = () => run(async () => {
    setQuestion(null);
    const result = await request(ruleId ? `/rules/${ruleId}/versions` : "/rules",
      ruleId ? { text: english } : { name: sample.rule.name, text: english });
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
        <button className={rule ? undefined : "main"} disabled={busy || !english.trim()} onClick={convert}>
          {busy ? "Converting…" : rule ? "Convert again" : "Convert to a rule"}
        </button>
        {busy && !sample.recorded && <span className="quiet" role="status">The first conversion can take up to a minute.</span>}
      </div>
      {question && <div className="note question" role="status"><span><b>The model asks. Nothing was saved.</b><br />{question}{sample.recorded && <small className="block">{recordedLabel(sample.recorded)}</small>}</span></div>}
      <ErrorNote>{error}</ErrorNote>
      {rule && !busy && (
        <>
          <h3>What the rule really does (version {rule.version})</h3>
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
    await request(`/rules/${rule.rule_id}/versions/${rule.version}/dry-run`, {});
    await reload();
  });
  return (
    <>
      <h2>Try the rule before it decides anything</h2>
      <p>A dry run applies the rule to the messages already stored. It saves no decisions.</p>
      <ErrorNote>{error}</ErrorNote>
      {!done && <button className="main" disabled={busy} onClick={test}>{busy ? "Testing…" : "Run the dry run"}</button>}
      {rule.dry_run_summary && done && <DryRun summary={rule.dry_run_summary} at={rule.dry_run_at} open />}
    </>
  );
}

function Activate({ rule, reload, done }) {
  const [name, setName] = useName();
  const { busy, error, run } = useAction();
  const path = `/rules/${rule.rule_id}/versions/${rule.version}`;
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
      <h2>A manager approves it</h2>
      <p>Only an approved rule can be active. From then on plain code decides, without the language model.</p>
      <ul>{rule.plain_english.map((line) => <li key={line}>{line}</li>)}</ul>
      <ErrorNote>{error}</ErrorNote>
      {done ? <p className="note good">Rule v{rule.version} is active, approved by {rule.approved_by}.</p> : (
        <div className="row">
          <input value={name} maxLength={200} onChange={(e) => setName(e.target.value)} placeholder="Your name" aria-label="Your name" />
          <button className="main" disabled={busy || !name.trim()} onClick={activate}>Approve and activate</button>
        </div>
      )}
    </>
  );
}

function Results({ sample, po, latest, reload, done }) {
  const { busy, error, run } = useAction();
  const receive = () => run(async () => {
    await sendXml(nextId(po), sample.xml);
    await reload();
  });
  return (
    <>
      <h2>One order, a result for every line</h2>
      <p>A rule decides only messages that arrive after it was activated. So the supplier sends its answer again, as a new message.</p>
      <ErrorNote>{error}</ErrorNote>
      {!done ? <button className="main" disabled={busy} onClick={receive}>Receive the supplier's new message</button> : (
        <>
          <LineTable ordered={po.lines} lines={latest.lines} />
          <p className="quiet">{latest.message_id} is now the current answer. The earlier one is superseded and has left the approval queue.</p>
        </>
      )}
    </>
  );
}

function Audit({ po, latest }) {
  const log = useLoad("/audit-log?limit=100", 3);
  const [ready, setReady] = useState(false);
  const decided = latest.lines.every((l) => l.outcome);
  useEffect(() => { if (decided) setReady(true); }, [decided]);
  return (
    <>
      <h2>Every decision is on record, and accepted changes become a change order</h2>
      <div className="split">
        <div>
          <h3>Audit log for {latest.message_id}</h3>
          <Loaded state={log}>
            {(data) => data.decisions.filter((d) => d.message_id.startsWith(`${latest.message_id}#`)).reverse().map((d) => (
              <div key={d.decision_id} className="entry">
                <Result line={d} history />
                <small className="block">{orderName(d.order_id)}, {time(d.decided_at)}{d.rule_name && `, rule “${d.rule_name}” version ${d.rule_version}`}</small>
                <Differences value={d.differences} />
                <Cost value={d.cost_impact} />
              </div>
            ))}
          </Loaded>
        </div>
        {po.change_order ? <ChangeOrder value={po.change_order} />
          : <p className="quiet">{ready ? "No accepted line changes the order, so no change order is needed." : "Being checked…"}</p>}
      </div>
    </>
  );
}
