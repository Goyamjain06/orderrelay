import { useState } from "react";
import { useLoad } from "../api.js";
import { day, money, number, time } from "../format.js";
import { Acknowledgments, Differences, Loaded, Outcome, Reason } from "../ui.jsx";

export default function PurchaseOrders() {
  const list = useLoad("/purchase-orders", 5);
  const [chosen, setChosen] = useState(null);
  return (
    <Loaded state={list} isEmpty={(d) => d.purchase_orders.length === 0}
      empty="No purchase orders with lines yet. The README shows how to send the sample.">
      {({ purchase_orders: orders }) => {
        const current = chosen ?? orders[0].po_number;
        return (
          <>
            <label className="inline">
              Purchase order
              <select value={current} onChange={(e) => setChosen(e.target.value)}>
                {orders.map((o) => (
                  <option key={o.po_number} value={o.po_number}>
                    {o.po_number} ({o.lines} lines, {o.messages} messages)
                  </option>
                ))}
              </select>
            </label>
            <PurchaseOrder key={current} poNumber={current} />
          </>
        );
      }}
    </Loaded>
  );
}

function PurchaseOrder({ poNumber }) {
  const po = useLoad(`/purchase-orders/${encodeURIComponent(poNumber)}`, 3);
  return (
    <Loaded state={po}>
      {({ lines, messages }) => (
        <>
          {messages.length === 0 && <p className="empty">The supplier has not answered yet.</p>}
          {messages.map((message, index) => (
            <Message key={message.id} message={message} ordered={lines} latest={index === 0} />
          ))}
        </>
      )}
    </Loaded>
  );
}

function Message({ message, ordered, latest }) {
  const find = (text) => ordered.find((o) => o.line_number === Number(text));
  return (
    <article className="panel">
      <div className="row between">
        <h2>{message.message_id} <small>{latest ? "latest answer" : "earlier answer"}</small></h2>
        <span className="quiet">
          Header <code>{message.header_code ?? "no code"}</code>, received {time(message.received_at)},{" "}
          <a href={`/api/acknowledgments/${message.id}/raw`} target="_blank" rel="noreferrer">original XML</a>
        </span>
      </div>
      <div className="scroll">
        <table>
          <thead>
            <tr><th>Line</th><th>Ordered</th><th>Supplier sent</th><th>Difference</th><th>Result</th><th>Rule</th></tr>
          </thead>
          <tbody>
            {message.lines.map((line, index) => (
              <Line key={index} line={line} order={find(line.line_number)} />
            ))}
            {message.not_acknowledged.map((n) => (
              <tr key={`missing-${n}`}>
                <td>{n}</td>
                <td><Ordered order={find(n)} /></td>
                <td colSpan={4} className="quiet">Not acknowledged in this message</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {message.change_order && <ChangeOrder value={message.change_order} />}
    </article>
  );
}

function Line({ line, order }) {
  return (
    <tr>
      <td>{line.line_number ?? "–"}</td>
      <td><Ordered order={order} /></td>
      <td><Acknowledgments value={line.acknowledgments} /></td>
      <td>{line.differences ? <Differences value={line.differences} /> : "–"}</td>
      <td>
        {line.outcome ? <Outcome value={line.outcome} /> : <span className="quiet">{line.status}</span>}
        {line.reason && <small className="block"><Reason value={line.reason} /></small>}
        {line.detail && <small className="block">{line.detail}</small>}
        {line.action && (
          <small className="block">
            {line.action === "approve" ? "Approved" : "Rejected"} by {line.reviewer}
          </small>
        )}
      </td>
      <td>{line.rule_id ? <>{line.rule_name} <b>v{line.rule_version}</b></> : <span className="quiet">No rule</span>}</td>
    </tr>
  );
}

function Ordered({ order }) {
  if (!order) return <span className="quiet">Not on this PO</span>;
  return (
    <>
      {order.item}
      <small className="block">{number(order.quantity)} {order.uom} at {money(order.unit_price)}</small>
      <small className="block">due {day(order.delivery_date)}</small>
    </>
  );
}

function ChangeOrder({ value }) {
  return (
    <details className="dryrun" open>
      <summary>Change order for the accepted changes: <b>{value.label}</b></summary>
      <pre>{JSON.stringify(value.changePurchaseOrder, null, 2)}</pre>
      <p className="quiet">The ERP itself would fill in {value.filled_in_by_erp.join(" and ")}.</p>
    </details>
  );
}
