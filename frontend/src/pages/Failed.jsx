import { request, useAction, useLoad } from "../api.js";
import { day, money, number } from "../format.js";
import { ErrorNote, Loaded } from "../ui.jsx";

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
    <>
      <p className="quiet">These replies failed 3 times. A retry gives 3 new attempts.</p>
      <ErrorNote>{error}</ErrorNote>
      <Loaded state={failed} isEmpty={(d) => d.total === 0} empty="Nothing has failed.">
        {(data) => (
          <div className="panel scroll">
            <table>
              <thead><tr><th>Message</th><th>Order</th><th>Reply</th><th>Error</th><th /></tr></thead>
              <tbody>
                {data.replies.map((r) => (
                  <tr key={r.id}>
                    <td>{r.message_id}</td>
                    <td>{r.order_id}</td>
                    <td>{r.item === null ? "No values to compare" : `${number(r.quantity)} × ${r.item}, ${money(r.unit_price)}, ${day(r.delivery_date)}`}</td>
                    <td className="wrap"><code>{r.last_error}</code></td>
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
    </>
  );
}
