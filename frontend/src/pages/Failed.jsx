import { request, useAction, useLoad } from "../api.js";
import { day, messageName, money, number, orderName } from "../format.js";
import { ErrorNote, Loaded } from "../ui.jsx";

/** The part of Operations with replies that need a retry. */
export default function Failed({ overview }) {
  const failed = useLoad("/failed-replies", 3);
  const { busy, error, run } = useAction();
  const retry = (id) => run(async () => {
    try {
      await request(`/failed-replies/${id}/retry`, {});
    } finally {
      failed.reload();
      overview.reload();
    }
  });
  return (
    <section id="failed">
      <h2 className="section">Failed replies</h2>
      <ErrorNote>{error}</ErrorNote>
      <Loaded state={failed} isEmpty={(d) => d.total === 0} empty="Nothing has failed. A reply that cannot be processed after 3 attempts appears here, with a Retry button.">
        {(data) => (
          <div className="panel">
            <p className="quiet">These replies failed 3 times. A retry gives 3 new attempts.</p>
            <table className="cards">
              <thead><tr><th>Message</th><th>Order</th><th>Reply</th><th>Error</th><th /></tr></thead>
              <tbody>
                {data.replies.map((r) => (
                  <tr key={r.id}>
                    <td data-label="Message">{messageName(r)}</td>
                    <td data-label="Order">{orderName(r.order_id)}</td>
                    <td data-label="Reply">{r.item === null ? "No values to compare" : `${number(r.quantity)} × ${r.item}, ${money(r.unit_price)}, ${day(r.delivery_date)}`}</td>
                    <td className="wrap" data-label="Error"><code>{r.last_error}</code></td>
                    <td><button disabled={busy} onClick={() => retry(r.id)}>Retry</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
            {data.total > data.replies.length && (
              <p className="quiet">Showing {number(data.replies.length)} of {number(data.total)}</p>
            )}
          </div>
        )}
      </Loaded>
    </section>
  );
}
