import { OUTCOMES, REASONS, describe } from "./format.js";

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
  if (state.loading) return <p className="quiet" role="status">Loading…</p>;
  if (!state.data) return <ErrorNote onRetry={state.reload}>{state.error}</ErrorNote>;
  return (
    <>
      {state.error && (
        <ErrorNote onRetry={state.reload}>{state.error} Showing older data.</ErrorNote>
      )}
      {isEmpty?.(state.data) ? <p className="empty">{empty}</p> : children(state.data)}
    </>
  );
}

export function Differences({ value }) {
  if (!value || value.order_found === false) return <span className="quiet">No order to compare</span>;
  const words = Object.values(describe(value));
  if (words.length === 0) return <span className="quiet">None</span>;
  return words.map((word) => <span key={word} className="diff">{word}</span>);
}

export const Reason = ({ value }) => REASONS[value] ?? value;
