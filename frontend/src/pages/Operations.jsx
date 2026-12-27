import { OUTCOMES, number } from "../format.js";
import { Empty, Loaded, Outcome } from "../ui.jsx";
import Failed from "./Failed.jsx";

export default function Operations({ overview }) {
  return (
    <Loaded state={overview}
      isEmpty={(d) => d.pending + d.failed + Object.values(d.outcomes).reduce((a, b) => a + b, 0) === 0}
      empty={<Empty>Counts of accepted, rejected and waiting replies appear here once suppliers answer.</Empty>}>
      {(data) => {
        const total = Object.values(data.outcomes).reduce((a, b) => a + b, 0);
        return (
          <>
            <section className="panel">
              <h2>{number(total)} replies decided</h2>
              {total === 0 ? (
                <p className="empty">No replies have been decided yet.</p>
              ) : (
                <div className="bar" aria-hidden="true">
                  {Object.keys(OUTCOMES).map((name) => data.outcomes[name] > 0 && (
                    <span key={name} className={name} style={{ flexGrow: data.outcomes[name] }}
                      title={`${OUTCOMES[name].label}: ${number(data.outcomes[name])}`} />
                  ))}
                </div>
              )}
              <div className="tiles">
                {Object.keys(OUTCOMES).map((name) => (
                  <div key={name} className="tile">
                    <Outcome value={name} />
                    <b>{number(data.outcomes[name])}</b>
                    <small>{total ? `${((data.outcomes[name] / total) * 100).toFixed(1)}%` : "–"}</small>
                  </div>
                ))}
              </div>
            </section>
            <section className="tiles">
              <a className="tile panel" href="#queue">
                Waiting for your review<b>{number(data.waiting_for_review)}</b>
                <small>Open the queue</small>
              </a>
              <div className="tile panel">
                Waiting for the worker<b>{number(data.pending)}</b>
                <small>Received, not decided yet</small>
              </div>
              <div className="tile panel">
                Failed<b>{number(data.failed)}</b>
                <small>Stopped after 3 attempts</small>
              </div>
            </section>
            {data.history > 0 && <p className="quiet">Not counted here: {number(data.history)} synthetic past replies, all handled. The dry run uses them.</p>}
            <Failed overview={overview} />
          </>
        );
      }}
    </Loaded>
  );
}
