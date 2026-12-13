import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { api, Load, useAction, useInventoryPost } from "./api";
import { money, photo, when } from "./events";
import { Meta } from "./Explore";
import { Confirm } from "./Bookings";

function Back() {
  return (
    <Link className="back" to="/admin/events">
      <ArrowLeft />
      Manage events
    </Link>
  );
}
function localTime(value) {
  const d = new Date(value);
  return new Date(+d - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 19);
}
export function eventBody(fields, event) {
  const body = {
    ...fields,
    starts_at: new Date(fields.starts_at).toISOString(),
  };
  if (event && localTime(event.starts_at) === localTime(body.starts_at))
    body.starts_at = event.starts_at;
  if (!event) body.seats_available = Number(fields.seats_available);
  return body;
}
export function Editor({ event, onClose }) {
  const nav = useNavigate();
  const { run, error, busy } = useAction();
  const [stale, setStale] = useState(false);
  function submit(e) {
    e.preventDefault();
    if (stale) return;
    const fields = Object.fromEntries(new FormData(e.currentTarget));
    run(async () => {
      try {
        const saved = await api(
          event ? "/events/" + event.id : "/events",
          event ? "PUT" : "POST",
          eventBody(fields, event),
          { revision: event?.revision },
        );
        if (event) onClose(true);
        else nav("/admin/" + saved.id, { replace: true });
      } catch (err) {
        if (err.status === 412) setStale(true);
        throw err;
      }
    });
  }
  return (
    <section className="narrow">
      <Back />
      <h1>{event ? "Edit event" : "New event"}</h1>
      <p className="mt-2">
        {event
          ? "Use Add seats on the event page to increase availability."
          : "Upcoming events appear in the customer view as soon as you create them."}
      </p>
      <form
        className="panel editor grid sm:grid-cols-2 gap-5"
        onSubmit={submit}
      >
        {Object.entries({
          name: ["Event name", 200],
          event_code: ["Event code", 50],
          venue: ["Venue", 255],
          category: ["Category", 50],
        }).map(([key, [label, length]]) => (
          <label key={key}>
            {label}
            <input
              required
              pattern=".*\S.*"
              maxLength={length}
              name={key}
              defaultValue={event?.[key]}
            />
          </label>
        ))}
        <label>
          Start (local time)
          <input
            required
            type="datetime-local"
            name="starts_at"
            step="1"
            defaultValue={event ? localTime(event.starts_at) : ""}
          />
        </label>
        <label>
          Ticket price ($)
          <input
            required
            min="0"
            max="9999999999.99"
            step="0.01"
            type="number"
            name="ticket_price"
            defaultValue={event?.ticket_price}
          />
        </label>
        {!event && (
          <label>
            Available seats
            <input
              required
              type="number"
              min="0"
              max="2147483647"
              name="seats_available"
            />
          </label>
        )}
        <div className="sm:col-span-2">
          {error}
          <div className="flex gap-3">
            {stale && (
              <button
                type="button"
                className="outlineBtn"
                onClick={() => onClose(true)}
              >
                Discard draft and reload
              </button>
            )}
            <button disabled={busy || stale} className="primary">
              {event ? "Save changes" : "Create event"}
            </button>
            <button
              type="button"
              className="outlineBtn"
              onClick={() => (event ? onClose(false) : nav("/admin/events"))}
            >
              Cancel
            </button>
          </div>
        </div>
      </form>
    </section>
  );
}
export function Report({ id }) {
  const [page, go] = useState(1),
    [status, filter] = useState("");
  const path = "/admin/events/" + id;
  return (
    <>
      <Load path={path + "/summary"}>
        {(s) => (
          <div className="stats grid grid-cols-2 md:grid-cols-4 gap-3">
            {Object.entries({
              "Available seats": s.seats_available,
              "Confirmed tickets": s.confirmed_tickets,
              "Cancelled tickets": s.cancelled_tickets,
              "Confirmed value": money(s.confirmed_booking_value),
            }).map(([label, n]) => (
              <div key={label} className="panel">
                <p>{label}</p>
                <strong>{n}</strong>
              </div>
            ))}
          </div>
        )}
      </Load>
      <div className="spread sectionTitle">
        <h2>Bookings</h2>
        <select
          aria-label="Booking status"
          value={status}
          onChange={(e) => {
            filter(e.target.value);
            go(1);
          }}
        >
          <option value="">All statuses</option>
          <option value="confirmed">Confirmed</option>
          <option value="cancelled">Cancelled</option>
        </select>
      </div>
      <Load
        path={
          path + "/bookings?page=" + page + (status ? "&status=" + status : "")
        }
      >
        {(data) => (
          <>
            {data.items.map((b) => (
              <div key={b.id} className="row panel">
                <div>
                  <b>{b.customer.email}</b>
                  <p>
                    IRL-{b.id} · {when(b.booked_at)}
                  </p>
                </div>
                <div>
                  {b.tickets} {b.tickets === 1 ? "ticket" : "tickets"} ·{" "}
                  {money(b.total_price)}{" "}
                  <span
                    className={
                      "inventory " + (b.status === "cancelled" ? "sold" : "")
                    }
                  >
                    {b.status}
                  </span>
                </div>
              </div>
            ))}
            {!data.items.length && (
              <div className="panel emptyReport">
                <p>No {status} bookings found.</p>
              </div>
            )}
            {data.total > data.page_size && (
              <div className="spread mt-4">
                <button disabled={page === 1} onClick={() => go(page - 1)}>
                  Previous
                </button>
                Page {page}
                <button
                  disabled={page * data.page_size >= data.total}
                  onClick={() => go(page + 1)}
                >
                  Next
                </button>
              </div>
            )}
          </>
        )}
      </Load>
    </>
  );
}
function Controls({ event, refresh, userId }) {
  const { post, pending } = useInventoryPost(
    userId,
    "/events/" + event.id + "/add-seats",
  );
  const [editing, edit] = useState(false);
  const nav = useNavigate();
  const { run, busy, error } = useAction();
  function addSeats(seats) {
    run(async () => {
      await post({ seats });
      refresh();
    });
  }
  if (editing)
    return (
      <Editor
        event={event}
        onClose={(saved) => (saved ? refresh() : edit(false))}
      />
    );
  return (
    <section className="narrow">
      <Back />
      <div className="adminIntro">
        <img src={photo(event)} alt="" />
        <div>
          <h1>{event.name}</h1>
          <Meta event={event} />
          <p className="mt-4">
            {event.event_code} · {event.category} · {money(event.ticket_price)}{" "}
            per ticket
          </p>
        </div>
      </div>
      <div className="spread mt-6">
        <div className="flex gap-2">
          <button className="outlineBtn" onClick={() => edit(true)}>
            Edit event
          </button>
          <Confirm
            title="Delete event"
            onConfirm={async () => {
              await api("/events/" + event.id, "DELETE");
              nav("/admin/events", { replace: true });
            }}
          >
            Permanently delete {event.name}? Events with bookings cannot be
            deleted.
          </Confirm>
        </div>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const seats = Number(e.currentTarget.elements.seats.value);
            addSeats(seats);
          }}
        >
          <input
            aria-label="Additional seats"
            className="max-w-28"
            type="number"
            min="1"
            max={2147483647 - event.seats_available}
            name="seats"
            required
            placeholder="Seats"
          />
          <button className="primary" disabled={busy}>
            Add seats
          </button>
        </form>
      </div>
      {error}
      {!busy &&
        pending.map(({ key, data }) => (
          <div key={key}>
            <p>We could not confirm your earlier seat addition.</p>
            <button
              type="button"
              className="outlineBtn"
              onClick={() => addSeats(data.seats)}
            >
              Retry adding {data.seats} {data.seats === 1 ? "seat" : "seats"}
            </button>
          </div>
        ))}
      <Report id={event.id} />
    </section>
  );
}
export function AdminEvent({ userId }) {
  const { id } = useParams(),
    [version, set] = useState(0);
  return (
    <Load key={version} path={"/events/" + id}>
      {(event) => (
        <Controls
          key={event.id}
          event={event}
          userId={userId}
          refresh={() => set(version + 1)}
        />
      )}
    </Load>
  );
}
