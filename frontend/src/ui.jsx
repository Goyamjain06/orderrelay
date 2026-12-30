import { request, useAction } from "./api.js";
import { OUTCOMES, changes, costWords, day, describe, money, number } from "./format.js";
import { Json } from "./xml.jsx";

export function Outcome({ value }) {
  const { label, icon } = OUTCOMES[value];
  return (
    <span className={`outcome ${value}`}>
      <span className="dot" aria-hidden="true">{icon}</span>
      {label}
    </span>
  );
}

export function ErrorNote({ children, onRetry }) {
  if (!children) return null;
  return (
    <div className="note error" role="alert">
      <span>{children}</span>
      {onRetry && <button onClick={onRetry}>Try again</button>}
    </div>
  );
}

/** Loading, error and empty states in one place; otherwise the content. */
export function Loaded({ state, isEmpty, empty, children }) {
  const waking = state.waking && (
    <div className="note question" role="status">
      <span><b>The demo server is waking up.</b><br />It sleeps when nobody uses it. This can take a minute or two, and the page continues by itself.</span>
    </div>
  );
  if (state.loading) return waking || <p className="quiet" role="status">Loading…</p>;
  if (!state.data) return <ErrorNote onRetry={state.reload}>{state.error}</ErrorNote>;
  return (
    <>
      {waking}
      {state.error && (
        <ErrorNote onRetry={state.reload}>{state.error} Showing older data.</ErrorNote>
      )}
      {isEmpty?.(state.data) ? <p className="empty">{empty}</p> : children(state.data)}
    </>
  );
}

/** Starts the shared demo from clean data, after a warning if someone else
    used it in the last minutes. */
export function StartDemo({ children, className, onReady }) {
  const { busy, error, inUse, run, clear } = useAction();
  const start = (force) => run(async () => {
    const { run: mine } = await request("/demo/reset", { force });
    localStorage.setItem("run", mine);
    await onReady();
  });
  return (
    <>
      <button className={className} disabled={busy} onClick={() => start(false)}>
        {busy ? "Preparing…" : children}
      </button>
      {inUse ? (
        <div className="note question ask" role="alert">
          <span>{error}</span>
          <span className="row">
            <button disabled={busy} onClick={clear}>Leave it</button>
            <button className="main" disabled={busy} onClick={() => start(true)}>Start anyway</button>
          </span>
        </div>
      ) : <ErrorNote>{error}</ErrorNote>}
    </>
  );
}

export const recordedLabel = (recorded) =>
  `Recorded output from ${recorded.model}, ${day(recorded.recorded_at.slice(0, 10))}`;

/** Shown where there is no language model: the texts that can be replayed. */
export function Examples({ recorded, chosen, onPick }) {
  if (!recorded) return null;
  return (
    <div className="examples">
      <p><span className="tag">{recordedLabel(recorded)}</span></p>
      <p className="quiet">
        This server has no language model. These example rules replay what the model really answered.
        For any other text, live conversion runs only in the local version.
      </p>
      <div className="row">
        {recorded.examples.map((text) => (
          <button key={text} type="button" aria-pressed={text === chosen} onClick={() => onPick(text)}>{text}</button>
        ))}
      </div>
    </div>
  );
}

export function Differences({ value }) {
  if (!value || value.order_found === false) return <span className="quiet">No order to compare</span>;
  if (value.compared === false) return <span className="quiet">Not compared</span>;
  const words = Object.values(describe(value));
  if (words.length === 0) return <span className="quiet">None</span>;
  return words.map((word) => <span key={word} className="diff">{word}</span>);
}

/** What the supplier sent for a line, field by field, in their own words. */
export function Acknowledgments({ value }) {
  if (value.length === 0) return <span className="quiet">No acknowledgment</span>;
  return value.map(({ AcknowledgmentCode: code, ...fields }, index) => (
    <div key={index} className="ack">
      <code>{code ?? "no code"}</code>
      {Object.entries(fields).map(([name, text]) => (
        <small key={name} className="block">{name}: {text}</small>
      ))}
    </div>
  ));
}

/** An empty page says what belongs there and links to the demo. */
export function Empty({ title = "Nothing here yet", children }) {
  return (
    <div className="empty">
      <b>{title}</b>
      <p>{children}</p>
      <a className="button" href="#home">Open the demo</a>
    </div>
  );
}

/** One plain sentence. With `history`, what was decided then, even if replaced. */
export function Result({ line, history }) {
  if (line.superseded && !history) {
    return (
      <span className="result superseded">
        <span className="dot" aria-hidden="true">↻</span>
        <span>
          Superseded: the supplier sent a newer answer ({line.replaced_by})
          {line.why && <small className="block">Earlier result: {line.why}</small>}
        </span>
      </span>
    );
  }
  if (!line.why) {
    return <span className="quiet">{line.status === "failed" ? "Failed, see Operations" : "Being checked…"}</span>;
  }
  return (
    <span className={`result ${line.outcome}`}>
      <span className="dot" aria-hidden="true">{OUTCOMES[line.outcome].icon}</span>
      <span>
        {line.why}
        {line.action && (
          <small className="block">{line.action === "approve" ? "Approved" : "Rejected"} by {line.reviewer}</small>
        )}
        {line.replaced_by && !history && <small className="block">Later replaced by {line.replaced_by}</small>}
      </span>
    </span>
  );
}

export function Ordered({ order }) {
  if (!order) return <span className="quiet">Not on this PO</span>;
  return (
    <>
      <b>{order.item}</b>
      <small className="block">{number(order.quantity)} units at {money(order.unit_price)}</small>
      <small className="block">due {day(order.delivery_date)}</small>
    </>
  );
}

export function Cost({ value }) {
  const words = costWords(value);
  return words && <span className="cost">{words}</span>;
}

export const reasonsOf = (acknowledgments) =>
  (acknowledgments ?? []).map((a) => a.AcknowledgmentReason).filter(Boolean).join(", ");

function Answer({ order, line, earlier }) {
  // No values to compare: show the supplier's own codes instead.
  if (!line.differences || line.differences.compared === false || line.item === null) {
    return <Acknowledgments value={line.acknowledgments} />;
  }
  const list = changes(order, line, earlier);
  const reasons = reasonsOf(line.acknowledgments);
  return (
    <>
      {list.length === 0 ? "As ordered" : list.map((text) => <span key={text} className="diff">{text}</span>)}
      {reasons && <small className="block">{reasons}</small>}
      <Cost value={line.cost_impact} />
    </>
  );
}

/** Ordered against answered, one row per line. Used by the demo and the PO page.
    `earlier` holds the lines of the answer before this one. */
export function LineTable({ ordered, lines, earlier = [], missing = [], results = true }) {
  const find = (value) => ordered.find((o) => o.line_number === Number(value));
  return (
    <table className="cards lines">
      <thead>
        <tr><th>Line</th><th>Ordered</th><th>Supplier's answer</th>{results && <th>Result</th>}</tr>
      </thead>
      <tbody>
        {lines.map((line, index) => (
          <tr key={index}>
            <td data-label="Line">{line.line_number ?? "–"}</td>
            <td data-label="Ordered"><Ordered order={find(line.line_number)} /></td>
            <td data-label="Supplier's answer"><Answer order={find(line.line_number)} line={line}
              earlier={earlier.find((e) => e.line_number === line.line_number)} /></td>
            {results && <td data-label="Result"><Result line={line} /></td>}
          </tr>
        ))}
        {missing.map((value) => (
          <tr key={`missing-${value}`}>
            <td data-label="Line">{value}</td>
            <td data-label="Ordered"><Ordered order={find(value)} /></td>
            <td data-label="Supplier's answer" className="quiet">No answer yet</td>
            {results && <td data-label="Result">–</td>}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** `added` holds the numbers of the lines that a person approved. */
export function ChangeOrder({ value, added = [] }) {
  const order = value.changePurchaseOrder;
  return (
    <section className="changeorder">
      <h3>Change order for the accepted changes</h3>
      <p><span className="tag">{value.label}</span></p>
      <ul>
        {value.cost_impact.map((cost) => (
          <li key={cost.line_number}>
            {added.includes(cost.line_number) ? <mark>Line {cost.line_number}: {costWords(cost)}, approved by a person</mark>
              : <>Line {cost.line_number}: {costWords(cost)}</>}
          </li>
        ))}
      </ul>
      <Json value={order} depth={2} label="Change order as JSON" note="approved line marked"
        marked={order.PurchaseOrderEntryLine.filter((l) => added.includes(l.LineNumber))} />
      <p className="quiet">An ERP would fill in {value.filled_in_by_erp.join(" and ")} itself.</p>
    </section>
  );
}

/** A typed name with a visible label, e.g. "Written by". */
export function NameField({ label, value, onChange }) {
  return (
    <label className="who">
      {label}
      <input required maxLength={200} value={value} onChange={(e) => onChange(e.target.value)} placeholder="Your name" />
    </label>
  );
}

/** Why the Approve button is off: this person wrote the rule. */
export function SameNameNote({ author }) {
  return <p className="note question" role="status">{author} wrote this version, so someone else must approve it.</p>;
}
