import { useState, useEffect, useRef, useEffectEvent } from "react";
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
function TicketLoader({ label = "Loading" }) {
  return <img className="ticketLoader" src="/irl-loader.svg" alt={label} />;
}

export function ActionLabel({ busy, children, message = "Loading" }) {
  if (!busy) return children;
  return (
    <span className="actionLoader" role="status">
      <span className="invisible">{children}</span>
      <TicketLoader label="" />
      <span className="sr-only">{message}</span>
    </span>
  );
}

// Keep the current page visible during background checks. A failed refresh
// must not discard a selection or imply a reservation was successful.
export function useInventoryRefresh(path, onData) {
  const receive = useEffectEvent(onData);
  useEffect(() => {
    if (!path) return;
    let active = true;
    let running = false;
    async function refresh() {
      if (running || document.hidden) return;
      running = true;
      try {
        const data = await api(path);
        if (active) receive(data);
      } catch {
        // Keep the last snapshot and retry on the next tick.
      } finally {
        running = false;
      }
    }
    const timer = setInterval(refresh, 15000);
    window.addEventListener("focus", refresh);
    return () => {
      active = false;
      clearInterval(timer);
      window.removeEventListener("focus", refresh);
    };
  }, [path]);
}

export function Load({ path, children, fallback, refreshInventory = false }) {
  const [retry, setRetry] = useState(0);
  const [state, set] = useState({});
  useInventoryRefresh(refreshInventory && state.path === path && path, (data) =>
    set({ data, path }),
  );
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
        <div className="pageLoader" role="status">
          <TicketLoader />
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
// A reload may interrupt fetch after PostgreSQL has already committed the write.
function readPending(storageKey) {
  try {
    const pending = JSON.parse(sessionStorage.getItem(storageKey) ?? "{}");
    if (
      pending &&
      Object.entries(pending).every(
        ([body, item]) => item?.key && JSON.stringify(item.data) === body,
      )
    )
      return pending;
  } catch {
    // An unreadable key must not silently become a new booking.
  }
  throw Error(
    "Could not read the previous request. Check your bookings or inventory before trying again.",
  );
}

export function useInventoryPost(userId, path) {
  const storageKey = "irl:pending:" + userId + ":" + path;
  const [pending, setPending] = useState(() => {
    try {
      return readPending(storageKey);
    } catch {
      return {};
    }
  });

  function save(requests) {
    if (Object.keys(requests).length)
      sessionStorage.setItem(storageKey, JSON.stringify(requests));
    else sessionStorage.removeItem(storageKey);
    setPending(requests);
  }

  function finish(request, key) {
    // A response can arrive after navigation or after another retry resolved.
    const current = readPending(storageKey);
    if (current[request]?.key !== key) return;
    delete current[request];
    save(current);
  }

  async function post(data, revision) {
    // Match by quantity within this account and endpoint. A refreshed event
    // may have a different revision, but a replay must use the original one.
    const request = JSON.stringify(data);
    const requests = readPending(storageKey);
    let attempt = requests[request];
    if (!attempt) {
      attempt = { key: crypto.randomUUID(), data, revision };
      try {
        save({ ...requests, [request]: attempt });
      } catch {
        throw Error(
          "Could not save retry details in this tab. No request was sent.",
        );
      }
    }
    try {
      const result = await api(path, "POST", data, {
        idempotencyKey: attempt.key,
        revision: attempt.revision,
      });
      finish(request, attempt.key);
      return result;
    } catch (error) {
      // Retain uncertain outcomes and allow the same account to sign back in.
      if ([400, 404, 409, 412, 422, 428].includes(error.status))
        finish(request, attempt.key);
      throw error;
    }
  }
  return { post, pending: Object.values(pending) };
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
