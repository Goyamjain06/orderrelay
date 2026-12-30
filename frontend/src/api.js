import { useCallback, useEffect, useRef, useState } from "react";

// The hosted demo sleeps when nobody uses it. There, no proper answer from the
// server usually means that it is waking up.
export const HOSTED = import.meta.env.VITE_HOSTED === "true";
const ASLEEP = "The demo server is waking up. This can take a minute or two.";

/** A random ID, so the shared demo can tell its visitors apart. */
function visitor() {
  let id = localStorage.getItem("visitor");
  if (!id) {
    id = Array.from(crypto.getRandomValues(new Uint32Array(2)), (n) => n.toString(36)).join("");
    localStorage.setItem("visitor", id);
  }
  return id;
}

/** Call the API with JSON. Throws an Error whose message can be shown to the user. */
export async function request(path, body) {
  return call(path, body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** Send a supplier's XML exactly as a supplier system would. */
export const sendXml = (messageId, xml) => call("/acknowledgments", {
  method: "POST",
  headers: { "Content-Type": "application/xml", "X-Message-ID": messageId },
  body: xml,
});

async function call(path, options) {
  let response;
  try {
    response = await fetch(`/api${path}`, {
      ...options, headers: { ...options.headers, "X-Visitor": visitor() },
    });
  } catch {
    if (HOSTED) throw Object.assign(new Error(ASLEEP), { waking: true });
    throw new Error("Cannot reach the server. Is it running?");
  }
  const data = await response.json().catch(() => null);
  // The API always answers with JSON. The host's own "please wait" page is not.
  if (HOSTED && data === null) throw Object.assign(new Error(ASLEEP), { waking: true });
  if (response.ok) return data;
  const detail = data?.detail;
  if (Array.isArray(detail)) {
    throw new Error(detail.map((d) => `${d.loc.at(-1)}: ${d.msg}`).join(". "));
  }
  throw Object.assign(new Error(detail ?? `The server answered with an error (${response.status}).`),
    { inUse: data?.in_use });
}

/** Load a path now, whenever it changes, and every `seconds` if given. */
export function useLoad(path, seconds) {
  const [state, setState] = useState({ path: null, data: null, error: null });
  const latest = useRef(0);
  const again = useRef(null);

  const reload = useCallback(async () => {
    const ticket = ++latest.current;
    let result;
    // No answer for a while: say why, instead of just "Loading…".
    const slow = HOSTED && setTimeout(() => {
      if (ticket === latest.current) setState((old) => ({ ...old, waking: true }));
    }, 4000);
    try {
      result = { data: await request(path), error: null, waking: false };
    } catch (error) {
      result = { error: error.waking ? null : error.message, waking: Boolean(error.waking) };
    }
    clearTimeout(slow);
    // Ignore an old answer that arrives after a newer request. On an error,
    // keep showing the last good data of the same page.
    if (ticket === latest.current) {
      setState((old) => ({
        path, data: old.path === path ? old.data : null, ...result,
      }));
      if (result.waking) again.current = setTimeout(() => reload(), 3000);
    }
  }, [path]);

  useEffect(() => {
    reload();
    // A hidden tab asks for nothing, so that a hosted demo can go to sleep.
    const refresh = () => { if (!document.hidden) reload(); };
    // Half as often on the small hosted server.
    const timer = seconds && setInterval(refresh, seconds * (HOSTED ? 2000 : 1000));
    if (seconds) document.addEventListener("visibilitychange", refresh);
    return () => {
      clearInterval(timer);
      clearTimeout(again.current);
      document.removeEventListener("visibilitychange", refresh);
      latest.current++;
    };
  }, [reload, seconds]);

  const current = state.path === path;
  return {
    data: current ? state.data : null,
    error: current ? state.error : null,
    loading: !current || (state.waking && !state.data),
    waking: Boolean(state.waking),
    reload,
  };
}

/** Run an action once at a time, and keep its error for display. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [inUse, setInUse] = useState(false);
  const run = async (action) => {
    setBusy(true);
    setError(null);
    setInUse(false);
    try {
      return await action();
    } catch (problem) {
      setError(problem.message);
      setInUse(Boolean(problem.inUse));
      return undefined;
    } finally {
      setBusy(false);
    }
  };
  const clear = () => {
    setError(null);
    setInUse(false);
  };
  return { busy, error, inUse, run, clear };
}

/** The typed name is remembered in this browser. There is no login. The author
    of a rule has their own `key`, because someone else has to approve it. */
export function useName(initial = "", key = "name") {
  const [name, setName] = useState(() => localStorage.getItem(key) || initial);
  const save = (value) => {
    localStorage.setItem(key, value);
    setName(value);
  };
  return [name, save];
}
