import { useState, useEffect } from "react";
import { Navigate, useNavigate, useParams } from "react-router-dom";
import {
  Timer,
  ShieldCheck,
  Smartphone,
  CreditCard,
  Landmark,
  Wallet,
  ArrowRight,
  Ticket,
} from "lucide-react";
import { api, Load, useAction } from "./api";
import { when, poster } from "./events";
import { BookingProgress } from "./BookingProgress";
import "./checkout.css";

const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
}).format;

const methods = [
  ["upi", "UPI", Smartphone],
  ["card", "Credit or debit card", CreditCard],
  ["bank", "Net banking", Landmark],
  ["wallet", "Wallet", Wallet],
];

export function Checkout() {
  const { id } = useParams();
  const path = "/checkout/" + id;
  return (
    <Load path={path} key={id}>
      {(data) =>
        data.status === "paid" ? (
          <Navigate replace to={"/bookings/" + data.booking_id} />
        ) : (
          <Payment hold={data} path={path} />
        )
      }
    </Load>
  );
}

function Payment({ hold, path }) {
  const nav = useNavigate();
  const { run, busy, error } = useAction();
  const { event } = hold;
  const [method, choose] = useState("upi");
  const [decline, simulate] = useState(false);
  const [paying, setPaying] = useState(false);
  const [closed, close] = useState(
    hold.status !== "active" ? hold.status : null,
  );
  // Convert the server interval once. A refresh must never restart five minutes.
  const [end] = useState(
    () =>
      Date.now() + (Date.parse(hold.expires_at) - Date.parse(hold.server_time)),
  );
  const [now, tick] = useState(Date.now);
  const seconds = Math.max(0, Math.ceil((end - now) / 1000));
  const clock = [Math.floor(seconds / 60), seconds % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
  const eventPath = "/events/" + event.id;
  useEffect(() => {
    const timer = setInterval(() => tick(Date.now()), 250);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    if (busy || closed) return;
    let active = true;
    async function check() {
      try {
        const current = await api(path);
        if (!active) return;
        if (current.status === "paid")
          nav("/bookings/" + current.booking_id, { replace: true });
        else if (current.status !== "active") close(current.status);
      } catch {
        // Network errors are recoverable. The payment endpoint verifies the hold.
      }
    }
    const timer = setInterval(check, 15000);
    window.addEventListener("focus", check);
    return () => {
      active = false;
      clearInterval(timer);
      window.removeEventListener("focus", check);
    };
  }, [path, nav, busy, closed]);
  if (!busy && (closed || !seconds))
    return (
      <Navigate
        replace
        to={eventPath}
        state={{
          notice:
            closed === "cancelled"
              ? "This checkout was cancelled."
              : "Your seat hold expired. Please select tickets again.",
        }}
      />
    );
  function cancel() {
    run(async () => {
      await api(path + "/cancel", "POST");
      nav(eventPath, { replace: true });
    });
  }
  function pay(e) {
    e.preventDefault();
    if (Date.now() >= end) {
      tick(Date.now());
      return;
    }
    run(async () => {
      setPaying(true);
      try {
        const result = await api(
          path + "/pay",
          "POST",
          decline ? { method, decline: true } : { method },
        );
        nav("/bookings/" + result.booking_id, {
          replace: true,
          state: { created: result.booking_id },
        });
      } catch (err) {
        if (err.status === 409)
          close(err.message.includes("expired") ? "expired" : "cancelled");
        simulate(false);
        throw err;
      } finally {
        setPaying(false);
      }
    });
  }
  return (
    <section className="paymentPage">
      {paying && <BookingProgress pendingText="Processing payment…" />}
      <div className="payHeading">
        <h1>Checkout</h1>
        <div
          className={
            "holdClock " +
            (seconds <= 30 ? "urgent" : seconds <= 120 ? "soon" : "")
          }
        >
          <Timer size={18} /> Seats held for{" "}
          <strong role="timer">{clock}</strong>
          <span style={{ width: Math.min(100, seconds / 3) + "%" }} />
        </div>
      </div>
      <div className="payLayout">
        <aside className="panel paySummary">
          <div
            className="payArt"
            style={{
              backgroundImage: poster(
                event,
                "linear-gradient(0deg,#181439e8,#18143928)",
              ),
            }}
          >
            <span>
              <Ticket size={17} /> Order summary
            </span>
            <h2>{event.name}</h2>
          </div>
          <div className="payDetails">
            <b>{when(event.starts_at)}</b>
            <p>{event.venue}</p>
            <div className="spread">
              <span>
                {hold.tickets} {hold.tickets === 1 ? "ticket" : "tickets"} ×{" "}
                {money(event.ticket_price)}
              </span>
              <b>{money(hold.total_price)}</b>
            </div>
            <div className="spread payTotal">
              <b>Total</b>
              <strong>{money(hold.total_price)}</strong>
            </div>
          </div>
        </aside>
        <form className="panel methods" onSubmit={pay}>
          <h2>Payment method</h2>
          <p>
            <ShieldCheck size={17} /> Simulated payment. No real money will be
            charged.
          </p>
          <fieldset disabled={busy} aria-label="Payment method">
            {methods.map(([id, name, Icon]) => (
              <label key={id}>
                <Icon size={21} />
                {name}
                <input
                  type="radio"
                  name="method"
                  value={id}
                  checked={method === id}
                  onChange={() => choose(id)}
                />
              </label>
            ))}
          </fieldset>
          <label className="decline">
            <input
              type="checkbox"
              checked={decline}
              disabled={busy}
              onChange={(e) => simulate(e.target.checked)}
            />{" "}
            Simulate a declined payment
          </label>
          {error}
          <button className="primary" disabled={busy || !seconds}>
            Pay {money(hold.total_price)} <ArrowRight size={18} />
          </button>
          <button
            type="button"
            className="leaveCheckout"
            disabled={busy}
            onClick={cancel}
          >
            Cancel checkout
          </button>
        </form>
      </div>
    </section>
  );
}
