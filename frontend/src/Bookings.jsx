import { Pager, pageNumber } from "./Pager";
import { useState, useRef, useEffect, useCallback } from "react";
import {
  Link,
  useParams,
  useLocation,
  useNavigate,
  useSearchParams,
} from "react-router-dom";
import { CircleCheck, Ticket, CircleX, Copy } from "lucide-react";
import { api, ActionLabel, Load, useAction } from "./api";
import { past, poster, money, when } from "./events";
import { BookingProgress } from "./BookingProgress";
import "./tickets.css";
import { Meta, useClock } from "./Explore";

export function Confirm({ title, children, onConfirm, pending }) {
  const ref = useRef(null);
  const { run, error, busy } = useAction();
  return (
    <>
      <button className="danger" onClick={() => ref.current.showModal()}>
        {title}
      </button>
      <dialog ref={ref} aria-label={title}>
        <h2>{title}?</h2>
        <p>{children}</p>
        {error}
        <div className="flex gap-3 justify-end flex-wrap">
          <button
            className="outlineBtn"
            disabled={busy}
            onClick={() => ref.current.close()}
          >
            Go back
          </button>
          <button
            className="danger"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await onConfirm();
                ref.current?.close();
              })
            }
          >
            <ActionLabel busy={busy}>{title}</ActionLabel>
          </button>
        </div>
      </dialog>
      {busy && pending}
    </>
  );
}
export function History() {
  useClock();
  const [params, navigate] = useSearchParams();
  const group = params.get("group");
  const tab = ["past", "cancelled"].includes(group) ? group : "upcoming";
  const page = pageNumber(params);
  function go(number) {
    navigate({ group: tab, page: String(number) });
  }
  const [notice, notify] = useState("");
  const [showCancellation, setShowCancellation] = useState(false);
  const finishCancellation = useCallback(() => setShowCancellation(false), []);
  if (showCancellation)
    return <BookingProgress cancellation onFinish={finishCancellation} />;
  return (
    <section className="narrow">
      <h1>My bookings</h1>
      <Load key={notice} path={"/bookings/me?group=" + tab + "&page=" + page}>
        {(data) => (
          <div className={notice ? "walletUpdated" : undefined}>
            <div className="chips">
              {Object.entries(data.counts).map(([key, count]) => (
                <button
                  key={key}
                  aria-pressed={key === tab}
                  onClick={() => {
                    navigate({ group: key });
                    notify("");
                  }}
                >
                  {key[0].toUpperCase() + key.slice(1)} ({count})
                </button>
              ))}
            </div>
            {tab === "upcoming" && data.affected_bookings > 0 && (
              <p role="status" className="panel">
                An organizer cancelled an event you booked.{" "}
                <Link to="?group=cancelled">View cancelled tickets</Link>
              </p>
            )}
            {notice && <p role="status">{notice}</p>}
            {!data.items.length && (
              <div className="center">
                <Ticket />
                <h3>No {tab.toLowerCase()} bookings</h3>
                <Link to="/explore">Explore events</Link>
              </div>
            )}
            {data.items.map((b) => (
              <article key={b.id} className="panel row">
                <Link className="rowLink" to={"/bookings/" + b.id}>
                  {b.event?.image_url && <img src={b.event.image_url} alt="" />}
                  <div>
                    <small>
                      IRL-{b.id} Â· {b.tickets}{" "}
                      {b.tickets === 1 ? "ticket" : "tickets"}
                    </small>
                    <h3>{b.event?.name || "View booking"}</h3>
                    {b.payment?.status === "refunded" && (
                      <p>Simulated refund · {money(b.payment.amount)}</p>
                    )}
                    {b.cancelled_by_event && (
                      <strong>Event cancelled by organizer</strong>
                    )}
                    {b.event && <Meta event={b.event} />}
                  </div>
                </Link>
                <div className="actions">
                  <strong>{money(b.total_price)}</strong>
                  {tab === "upcoming" && b.event && !past(b.event) && (
                    <Confirm
                      title="Cancel booking"
                      pending={<BookingProgress cancellation />}
                      onConfirm={async () => {
                        await api("/bookings/" + b.id + "/cancel", "POST");
                        setShowCancellation(
                          !window.matchMedia?.(
                            "(prefers-reduced-motion: reduce)",
                          ).matches,
                        );
                        if (page > 1 && data.items.length === 1) go(page - 1);
                        notify("Booking IRL-" + b.id + " cancelled.");
                      }}
                    >
                      This releases all tickets for {b.event.name}. This action
                      cannot be undone.
                    </Confirm>
                  )}
                </div>
              </article>
            ))}
            <Pager data={data} onPage={go} />
          </div>
        )}
      </Load>
    </section>
  );
}
function TicketInfo({ booking: b }) {
  const confirmed = b.status === "confirmed";
  const id = b.id;
  const { state } = useLocation();
  const navigate = useNavigate();
  const [animate] = useState(
    () =>
      confirmed &&
      state?.created === id &&
      !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
  );
  const [revealed, reveal] = useState(false);
  const finish = useCallback(() => reveal(true), []);
  // Consume this navigation's success flag so reloads and history visits stay quiet.
  useEffect(() => {
    if (state?.created === id) navigate(".", { replace: true, state: null });
  }, [state, id, navigate]);
  const [message, set] = useState("");
  useEffect(() => {
    if (message) {
      const timer = setTimeout(() => set(""), 2000);
      return () => clearTimeout(timer);
    }
  }, [message]);
  if (animate && !revealed) return <BookingProgress onFinish={finish} />;
  return (
    <section className={revealed ? "receipt revealTicket" : "receipt"}>
      <h1 className="receiptTitle">
        {confirmed ? (
          <span className="successMark">
            <CircleCheck />
          </span>
        ) : (
          <CircleX />
        )}
        {confirmed ? "Booking confirmed" : "Booking cancelled"}
      </h1>
      <p>
        {confirmed
          ? "Your tickets are saved in My bookings."
          : b.cancelled_by_event
            ? "The organizer cancelled this event. These tickets are no longer valid."
            : "These tickets are no longer valid."}
      </p>
      <article className="panel pass">
        <div
          className="passArt"
          style={{
            backgroundImage: poster(
              b.event,
              "linear-gradient(90deg,#110c2af5,#15103268)",
            ),
          }}
        >
          <span className="eyebrow">
            <Ticket />
            {b.event.category}
          </span>
          <h2>{b.event.name}</h2>
          <Meta event={b.event} />
        </div>
        <div className="passBody">
          <div className="spread">
            <div>
              <p>Booking reference</p>
              <button
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText("IRL-" + b.id);
                    set("Copied");
                  } catch {
                    set("Copy unavailable");
                  }
                }}
              >
                IRL-{b.id} <Copy size={15} />
                <span aria-live="polite">{message}</span>
              </button>
            </div>
            <span className={confirmed ? "validPass" : "voidPass"}>
              {b.status}
            </span>
          </div>
          <div className="spread perforation">
            <div>
              <p>Tickets</p>
              <strong>{b.tickets}</strong>
            </div>
            <div>
              <p>Booking total</p>
              <strong>{money(b.total_price)}</strong>
            </div>
          </div>
          {b.payment && (
            <div className="my-4 break-all">
              <b>
                Simulated payment · {b.payment.status} ·{" "}
                {b.payment.method.toUpperCase()}
              </b>
              <p>Reference {b.payment.reference}</p>
            </div>
          )}
          <p className="bookedAt">Booked {when(b.booked_at)}</p>
        </div>
      </article>
      <div className="grid sm:grid-cols-2 gap-3 mt-6">
        <Link to="/bookings" className="primary">
          <Ticket />
          My bookings
        </Link>
        <Link to="/explore" className="outlineBtn">
          Explore events
        </Link>
      </div>
    </section>
  );
}
export function Receipt() {
  const { id } = useParams();
  const { state } = useLocation();
  return (
    <Load
      path={"/bookings/" + id}
      fallback={state?.created ? <BookingProgress /> : undefined}
    >
      {(b) => <TicketInfo key={b.id} booking={b} />}
    </Load>
  );
}
