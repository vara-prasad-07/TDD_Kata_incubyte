import { EventFields } from "./EventFields";
import { eventBody } from "./eventForm";
import { Pager } from "./Pager";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { api, ActionLabel, Load, useAction, useInventoryPost } from "./api";
import { money, when, past } from "./events";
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
export function Editor({ event, onClose }) {
  const nav = useNavigate();
  const { run, error, busy } = useAction();
  const [stale, setStale] = useState(false);
  const [errors, setErrors] = useState({});
  const [picture, setPicture] = useState({});
  function submit(e) {
    e.preventDefault();
    if (stale) return;
    const form = e.currentTarget;
    const { body, issues } = eventBody(form, event);
    setErrors(issues);
    if (Object.keys(issues).length) {
      form.elements.namedItem(Object.keys(issues)[0])?.focus();
      return;
    }
    run(async () => {
      try {
        const saved = await api(
          event ? "/events/" + event.id : "/events",
          event ? "PUT" : "POST",
          { ...body, image: picture.data },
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
        noValidate
        onChange={(e) => {
          const name = e.target.name;
          if (errors[name]) setErrors({ ...errors, [name]: undefined });
        }}
        onSubmit={submit}
      >
        <EventFields
          event={event}
          errors={errors}
          picture={picture}
          setPicture={setPicture}
        />
        <div className="sm:col-span-2">
          {error}
          <div className="flex flex-wrap gap-3">
            {stale && (
              <button
                type="button"
                className="outlineBtn"
                onClick={() => onClose(true)}
              >
                Discard draft and reload
              </button>
            )}
            <button
              disabled={busy || stale || picture.loading || !!picture.error}
              className="primary"
            >
              <ActionLabel
                busy={busy || picture.loading}
                message={picture.loading ? "Reading image" : "Saving event"}
              >
                {event ? "Save changes" : "Create event"}
              </ActionLabel>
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
              "Held at checkout": s.held_tickets ?? 0,
              "Simulated payments": money(s.paid_total ?? 0),
              "Simulated refunds": money(s.refunded_total ?? 0),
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
                  {b.payment && (
                    <p>
                      Simulated · {b.payment.method.toUpperCase()} ·{" "}
                      {b.payment.status}
                    </p>
                  )}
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
            <Pager data={data} onPage={go} />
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
        {event.image_url && <img src={event.image_url} alt="" />}
        <div>
          <h1>{event.name}</h1>
          <Meta event={event} />
          <p className="mt-4">
            {event.event_code} · {event.category} · {money(event.ticket_price)}{" "}
            per ticket
          </p>
        </div>
      </div>
      {event.cancelled_at ? (
        <p className="mt-6" role="status">
          Event cancelled. Ticket sales are closed and all tickets are invalid.
        </p>
      ) : (
        <div className="spread mt-6 flex-wrap">
          <div className="flex gap-2 flex-wrap">
            <button className="outlineBtn" onClick={() => edit(true)}>
              Edit event
            </button>
            {!past(event) && (
              <Confirm
                title="Cancel event"
                onConfirm={async () => {
                  await api("/events/" + event.id + "/cancel", "POST");
                  refresh();
                }}
              >
                Cancel {event.name}? This permanently closes sales and cancels
                all confirmed tickets. Ticket holders will see a notice in My
                bookings. Booking history will be kept.
              </Confirm>
            )}
            <Confirm
              title="Delete event"
              onConfirm={async () => {
                await api("/events/" + event.id, "DELETE");
                nav("/admin/events", { replace: true });
              }}
            >
              Permanently delete {event.name}? Events with bookings cannot be
              deleted. For upcoming events with bookings, use Cancel event.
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
              <ActionLabel busy={busy} message="Adding seats">
                Add seats
              </ActionLabel>
            </button>
          </form>
        </div>
      )}
      {error}
      {!event.cancelled_at &&
        !busy &&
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
