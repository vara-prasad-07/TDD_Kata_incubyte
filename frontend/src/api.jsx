import { useState, useEffect, useRef } from "react";
export async function api(
  path,
  method = "GET",
  data,
  { idempotencyKey, revision } = {},
) {
  const token = sessionStorage.getItem("irl");
  const headers = {};
  if (revision) headers["Event-Revision"] = revision;
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  if (token) headers.Authorization = "Bearer " + token;
  if (data) headers["Content-Type"] = "application/json";
  let res;
  try {
    res = await fetch("/api" + path, {
      method,
      headers,
      body: JSON.stringify(data),
      signal: AbortSignal.timeout(15000),
    });
  } catch {
    throw Error(
      method === "GET"
        ? "Could not connect to IRL. Please try again."
        : "Connection lost. Check whether your change was saved before trying again.",
    );
  }
  if (res.status === 204) return;
  const result = await res.json().catch(() => null);
  if (res.ok && result) return result;
  if (token && res.status === 401 && token === sessionStorage.getItem("irl"))
    window.dispatchEvent(new Event("expired"));
  if (
    res.status === 403 &&
    result?.detail === "Admin access required." &&
    token === sessionStorage.getItem("irl")
  )
    window.dispatchEvent(new Event("roleChanged"));
  const detail = result?.detail;
  throw Object.assign(
    Error(
      Array.isArray(detail)
        ? detail.map((x) => x.msg).join(" ")
        : detail || "IRL is unavailable. Check the API connection.",
    ),
    { status: res.status },
  );
}
export function Load({ path, children, fallback }) {
  const [retry, setRetry] = useState(0);
  const [state, set] = useState({});
  useEffect(() => {
    let active = true;
    api(path).then(
      (data) => {
        if (active) set({ data, path });
      },
      (err) => {
        if (active) set({ error: err.message, path });
      },
    );
    return () => {
      active = false;
    };
  }, [path, retry]);
  if (state.path !== path)
    return (
      fallback ?? (
        <div className="center" role="status">
          Loading…
        </div>
      )
    );
  if (state.error)
    return (
      <div className="center">
        <p role="alert">{state.error}</p>
        <button
          className="outlineBtn"
          onClick={() => {
            set({});
            setRetry(retry + 1);
          }}
        >
          Try again
        </button>
      </div>
    );
  return children(state.data);
}
export function useInventoryPost() {
  // Keep the key across uncertain outcomes while this form is mounted.
  const pending = useRef(new Map());
  return async (path, data, revision) => {
    const request = JSON.stringify([path, data, revision]);
    const key = pending.current.get(request) ?? crypto.randomUUID();
    pending.current.set(request, key);
    try {
      const result = await api(path, "POST", data, {
        idempotencyKey: key,
        revision,
      });
      pending.current.delete(request);
      return result;
    } catch (error) {
      if (error.status >= 400 && error.status < 500 && error.status !== 408)
        pending.current.delete(request);
      throw error;
    }
  };
}

export function useAction() {
  const running = useRef(false);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function run(fn) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(e.message);
    } finally {
      running.current = false;
      setBusy(false);
    }
  }
  return { run, busy, error: error && <p role="alert">{error}</p> };
}
