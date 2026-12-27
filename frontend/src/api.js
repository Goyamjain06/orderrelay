import { useCallback, useEffect, useRef, useState } from "react";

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
    response = await fetch(`/api${path}`, options);
  } catch {
    throw new Error("Cannot reach the server. Is it running?");
  }
  const data = await response.json().catch(() => null);
  if (response.ok) return data;
  const detail = data?.detail;
  if (Array.isArray(detail)) {
    throw new Error(detail.map((d) => `${d.loc.at(-1)}: ${d.msg}`).join(". "));
  }
  throw new Error(detail ?? `The server answered with an error (${response.status}).`);
}

/** Load a path now, whenever it changes, and every `seconds` if given. */
export function useLoad(path, seconds) {
  const [state, setState] = useState({ path: null, data: null, error: null });
  const latest = useRef(0);

  const reload = useCallback(async () => {
    const ticket = ++latest.current;
    let result;
    try {
      result = { data: await request(path), error: null };
    } catch (error) {
      result = { error: error.message };
    }
    // Ignore an old answer that arrives after a newer request. On an error,
    // keep showing the last good data of the same page.
    if (ticket === latest.current) {
      setState((old) => ({
        path, data: old.path === path ? old.data : null, ...result,
      }));
    }
  }, [path]);

  useEffect(() => {
    reload();
    const timer = seconds && setInterval(reload, seconds * 1000);
    return () => {
      clearInterval(timer);
      latest.current++;
    };
  }, [reload, seconds]);

  const current = state.path === path;
  return {
    data: current ? state.data : null,
    error: current ? state.error : null,
    loading: !current,
    reload,
  };
}

/** Run an action once at a time, and keep its error for display. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const run = async (action) => {
    setBusy(true);
    setError(null);
    try {
      return await action();
    } catch (problem) {
      setError(problem.message);
      return undefined;
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, run };
}

/** The typed name is remembered in this browser. There is no login. */
export function useName() {
  const [name, setName] = useState(() => localStorage.getItem("name") ?? "");
  const save = (value) => {
    localStorage.setItem("name", value);
    setName(value);
  };
  return [name, save];
}
