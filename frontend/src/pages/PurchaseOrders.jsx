import { useState } from "react";
import { useLoad } from "../api.js";
import { time } from "../format.js";
import { ChangeOrder, Empty, LineTable, Loaded } from "../ui.jsx";
import { Xml } from "../xml.jsx";

export default function PurchaseOrders() {
  const list = useLoad("/purchase-orders", 5);
  const [chosen, setChosen] = useState(null);
  return (
    <Loaded state={list} isEmpty={(d) => d.purchase_orders.length === 0}
      empty={(
        <Empty title="No purchase orders yet">
          Each purchase order appears here with its lines, the supplier's answer and the result for every line.
        </Empty>
      )}>
      {({ purchase_orders: orders }) => {
        const current = chosen ?? orders[0].po_number;
        return (
          <>
            {orders.length > 1 && (
              <label className="inline">
                Purchase order
                <select value={current} onChange={(e) => setChosen(e.target.value)}>
                  {orders.map((o) => <option key={o.po_number}>{o.po_number}</option>)}
                </select>
              </label>
            )}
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
      {({ lines, messages, not_acknowledged: missing, change_order: order }) => {
        const current = messages.flatMap((m) => m.lines).filter((l) => !l.replaced_by)
          .sort((a, b) => Number(a.line_number) - Number(b.line_number));
        return (
          <>
            <section className="panel">
              <h2>{poNumber}</h2>
              <p className="quiet">
                {messages.length ? "The newest answer for each line, compared with the original order."
                  : <>The supplier has not answered yet. <a href="#home">Send the sample answer in the demo</a>.</>}
              </p>
              <LineTable ordered={lines} lines={current} missing={missing} />
              {order && <ChangeOrder value={order} />}
            </section>
            {messages.length > 0 && <h2 className="section">Messages received, newest first</h2>}
            {messages.map((m) => <Message key={m.id} message={m} ordered={lines} />)}
          </>
        );
      }}
    </Loaded>
  );
}

function Message({ message, ordered }) {
  const [open, setOpen] = useState(false);
  const old = message.lines.filter((l) => l.replaced_by).length;
  return (
    <details className="panel" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        <b>{message.message_id}</b>{" "}
        <span className="quiet">
          {time(message.received_at)}, {message.lines.length} {message.lines.length === 1 ? "line" : "lines"}
          {old > 0 && `, ${old} replaced by a newer answer`}
        </span>
      </summary>
      {open && (
        <div className="split">
          <RawXml message={message} />
          <div>
            <h3>What we read from it</h3>
            <LineTable ordered={ordered} lines={message.lines} />
          </div>
        </div>
      )}
    </details>
  );
}

function RawXml({ message }) {
  const raw = useLoad(`/acknowledgments/${message.id}`);
  return (
    <div>
      <h3>Raw XML as received, <mark>changed values</mark> marked</h3>
      <Loaded state={raw}>{(data) => <Xml text={data.xml} lines={message.lines} />}</Loaded>
    </div>
  );
}
