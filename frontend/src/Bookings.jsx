import { useState, useRef, useEffect, useCallback } from "react";
import { Link, useParams, useLocation, useNavigate } from "react-router-dom";
import { CircleCheck, Ticket, CircleX, Copy } from "lucide-react";
import { api, Load, useAction } from "./api";
import { past, photo, money, when } from "./events";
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
            {busy ? "Please wait…" : title}
          </button>
        </div>
      </dialog>
      {busy && pending}
    </>
  );
}
function Wallet({ bookings, events }) {
  useClock();
  const [tab, set] = useState("Upcoming");
  const [cancelled, cancel] = useState([]);
  const [notice, notify] = useState("");
  const [showCancellation, setShowCancellation] = useState(false);
  const finishCancellation = useCallback(() => setShowCancellation(false), []);
  const lookup = new Map(events.map((e) => [e.id, e]));
  const groups = { Upcoming: [], Past: [], Cancelled: [] };
  for (const b of bookings) {
    const event = lookup.get(b.event_id);
    const group =
      cancelled.includes(b.id) || b.status === "cancelled"
        ? "Cancelled"
        : event && past(event)
          ? "Past"
          : "Upcoming";
    groups[group].push({ ...b, event });
  }
  if (showCancellation)
    return <BookingProgress cancellation onFinish={finishCancellation} />;
  return (
    <div className={notice ? "walletUpdated" : undefined}>
      <div className="chips">
        {Object.entries(groups).map(([key, items]) => (
          <button
            key={key}
            aria-pressed={key === tab}
            onClick={() => {
              set(key);
              notify("");
            }}
          >
            {key} ({items.length})
          </button>
        ))}
      </div>
      {notice && <p role="status">{notice}</p>}
      {!groups[tab].length && (
        <div className="center">
          <Ticket />
          <h3>No {tab.toLowerCase()} bookings</h3>
          <Link to="/explore">Explore events</Link>
        </div>
      )}
      {groups[tab].map((b) => (
        <article key={b.id} className="panel row">
          <Link className="rowLink" to={"/bookings/" + b.id}>
            {b.event && <img src={photo(b.event)} alt="" />}
            <div>
              <small>
                IRL-{b.id} · {b.tickets}{" "}
                {b.tickets === 1 ? "ticket" : "tickets"}
              </small>
              <h3>{b.event?.name || "View booking"}</h3>
              {b.event && <Meta event={b.event} />}
            </div>
          </Link>
          <div className="actions">
            <strong>{money(b.total_price)}</strong>
            {tab === "Upcoming" && b.event && (
              <Confirm
                title="Cancel booking"
                pending={<BookingProgress cancellation />}
                onConfirm={async () => {
                  await api("/bookings/" + b.id + "/cancel", "POST");
                  setShowCancellation(
                    !window.matchMedia?.("(prefers-reduced-motion: reduce)")
                      .matches,
                  );
                  cancel((ids) => [...ids, b.id]);
                  notify("Booking IRL-" + b.id + " cancelled.");
                }}
              >
                This releases all tickets for {b.event.name}. This action cannot
                be undone.
              </Confirm>
            )}
          </div>
        </article>
      ))}
    </div>
  );
}
export function History() {
  return (
    <section className="narrow">
      <h1>My bookings</h1>
      <Load path="/bookings/me">
        {(bookings) =>
          bookings.length ? (
            <Load path="/events/search">
              {(events) => <Wallet bookings={bookings} events={events} />}
            </Load>
          ) : (
            <Wallet bookings={[]} events={[]} />
          )
        }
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
          : "These tickets are no longer valid."}
      </p>
      <article className="panel pass">
        <div
          className="passArt"
          style={{
            backgroundImage:
              "linear-gradient(90deg,#110c2af5,#15103268),url(" +
              photo(b.event) +
              ")",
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
