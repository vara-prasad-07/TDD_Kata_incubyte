import { useState } from "react";
import {
  Link,
  NavLink,
  Navigate,
  Routes,
  Route,
  useSearchParams,
  useLocation,
} from "react-router-dom";
import {
  LayoutDashboard,
  CalendarDays,
  Ticket,
  Compass,
  LogOut,
  Plus,
  ArrowRight,
  ChevronRight,
  Armchair,
  CalendarClock,
  TicketX,
  Search,
  MapPin,
  ChartNoAxesColumn,
} from "lucide-react";
import { AdminEvent, Editor, Report } from "./Admin";
import { Load } from "./api";
import { past, photo, when, money } from "./events";
import { useClock } from "./Explore";
import "./workspace.css";

export function Workspace({ user, logout, brand }) {
  const { pathname } = useLocation();
  return (
    <div className="workspace">
      <aside className="rail">
        <Link to="/admin" className="workBrand">
          {brand}
          <span>Admin</span>
        </Link>
        <nav aria-label="Administration">
          <NavLink to="/admin" end>
            <LayoutDashboard />
            Dashboard
          </NavLink>
          <NavLink
            to="/admin/events"
            className={
              /^\/admin\/(new|[0-9]+)$/.test(pathname) ? "active" : undefined
            }
          >
            <CalendarDays />
            Manage events
          </NavLink>
          <NavLink to="/admin/bookings">
            <Ticket />
            Bookings
          </NavLink>
        </nav>
        <div className="railBottom">
          <Link
            to="/explore"
            className="customerLink"
            title="Customer view"
            aria-label="Customer view"
          >
            <Compass />
            <span>Customer view</span>
          </Link>
          <div className="identity">
            <b>{user.email[0].toUpperCase()}</b>
            <div>
              <strong>Administrator</strong>
              <p title={user.email}>{user.email}</p>
            </div>
            <button onClick={logout} aria-label="Sign out" title="Sign out">
              <LogOut />
            </button>
          </div>
        </div>
      </aside>
      <main className="desk">
        <Routes>
          <Route path="/admin" element={<Catalog view="dashboard" />} />
          <Route path="/admin/events" element={<Catalog view="events" />} />
          <Route path="/admin/bookings" element={<Catalog view="bookings" />} />
          <Route path="/admin/new" element={<Editor />} />
          <Route path="/admin/:id" element={<AdminEvent userId={user.id} />} />
          <Route path="*" element={<Navigate to="/admin" replace />} />
        </Routes>
      </main>
    </div>
  );
}
function Header({ title, subtitle }) {
  return (
    <div className="spread workTitle">
      <div>
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
      <Link className="primary" to="/admin/new">
        <Plus />
        New event
      </Link>
    </div>
  );
}
function EventList({ events }) {
  if (!events.length)
    return (
      <div className="center panel">
        <CalendarDays />
        <h3>No events to show</h3>
      </div>
    );
  return (
    <div className="panel ledger">
      <div className="eventLine headings">
        <span>Event</span>
        <span>Local date & time</span>
        <span>Price</span>
        <span>Availability</span>
      </div>
      {events.map((e) => (
        <Link key={e.id} className="eventLine" to={"/admin/" + e.id}>
          <div className="listing">
            <img src={photo(e)} alt="" />
            <div>
              <b>{e.name}</b>
              <p>{e.venue}</p>
            </div>
          </div>
          <div className="lineDate">{when(e.starts_at)}</div>
          <div className="linePrice">{money(e.ticket_price)}</div>
          <span
            className={
              "inventory " +
              (past(e)
                ? "ended"
                : !e.seats_available
                  ? "sold"
                  : e.seats_available <= 10
                    ? "few"
                    : "")
            }
          >
            {past(e)
              ? "Past"
              : e.seats_available
                ? e.seats_available + " left"
                : "Sold out"}
          </span>
          <ChevronRight />
        </Link>
      ))}
    </div>
  );
}
function Spotlight({ event }) {
  return (
    <section className="spotlight panel">
      <div
        className="nextEvent"
        style={{
          backgroundImage:
            "linear-gradient(90deg,#100b2af2,#100b2a45),url(" +
            photo(event) +
            ")",
        }}
      >
        <span className="eyebrow">Next event</span>
        <h2>{event.name}</h2>
        <div className="meta">
          <span>
            <CalendarDays />
            {when(event.starts_at)}
          </span>
          <span>
            <MapPin />
            {event.venue}
          </span>
        </div>
        <Link to={"/admin/" + event.id}>
          Manage event <ArrowRight />
        </Link>
      </div>
      <Load path={"/admin/events/" + event.id + "/summary"}>
        {(s) => {
          const capacity = s.confirmed_tickets + s.seats_available;
          const pct = capacity
            ? Math.round((s.confirmed_tickets * 100) / capacity)
            : 0;
          return (
            <div className="pulse">
              <h3>
                <ChartNoAxesColumn />
                Ticket overview
              </h3>
              <div className="spread">
                <b>
                  {s.confirmed_tickets} of {capacity} booked
                </b>
                <span>{pct}%</span>
              </div>
              <progress
                aria-label="Confirmed tickets"
                max={capacity || 1}
                value={s.confirmed_tickets}
              />
              <div className="spread">
                <p>Available seats</p>
                <b>{s.seats_available}</b>
              </div>
              <div className="spread">
                <p>Confirmed value</p>
                <b>{money(s.confirmed_booking_value)}</b>
              </div>
            </div>
          );
        }}
      </Load>
    </section>
  );
}
function Dashboard({ events }) {
  const upcoming = events.filter((e) => !past(e));
  const metrics = [
    [CalendarDays, "Upcoming events", upcoming.length, "upcoming"],
    [CalendarClock, "Next 7 days", upcoming.filter(soon).length, "week"],
    [
      Armchair,
      "Available seats",
      upcoming.reduce((n, e) => n + e.seats_available, 0),
      "available",
    ],
    [
      TicketX,
      "Sold out",
      upcoming.filter((e) => !e.seats_available).length,
      "sold",
    ],
  ];
  return (
    <>
      <Header
        title="Dashboard"
        subtitle={new Date().toLocaleDateString("en-US", {
          weekday: "long",
          month: "long",
          day: "numeric",
          year: "numeric",
        })}
      />
      <div className="metrics">
        {metrics.map(([Icon, title, n, key]) => (
          <Link
            className="panel metric"
            key={key}
            to={"/admin/events?status=" + key}
          >
            <span>
              <Icon />
            </span>
            <div>
              <p>{title}</p>
              <strong>{n.toLocaleString()}</strong>
            </div>
          </Link>
        ))}
      </div>
      {upcoming.length > 0 && <Spotlight event={upcoming[0]} />}
      <div className="spread listTitle">
        <h2>Upcoming events</h2>
        <Link to="/admin/events">
          View all <ArrowRight />
        </Link>
      </div>
      <EventList events={upcoming.slice(0, 5)} />
    </>
  );
}
function soon(e) {
  return !past(e) && Date.parse(e.starts_at) <= Date.now() + 7 * 86400000;
}
const filters = {
  all: ["All events", () => true],
  upcoming: ["Upcoming", (e) => !past(e)],
  week: ["Next 7 days", soon],
  available: ["Available", (e) => !past(e) && e.seats_available > 0],
  sold: ["Sold out", (e) => !past(e) && !e.seats_available],
  past: ["Past", past],
};
function Manage({ events }) {
  const [query, set] = useState("");
  const [params, change] = useSearchParams();
  const status = Object.hasOwn(filters, params.get("status"))
    ? params.get("status")
    : "all";
  const matches = events.filter(
    (e) =>
      filters[status][1](e) &&
      [e.name, e.event_code, e.category, e.venue]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  return (
    <>
      <Header
        title="Manage events"
        subtitle="Update event details, ticket prices and seat availability."
      />
      <div className="tools">
        <div className="inputIcon">
          <Search />
          <input
            type="search"
            placeholder="Search events, venues, codes or categories"
            aria-label="Find event"
            value={query}
            onChange={(e) => set(e.target.value)}
          />
        </div>
        <select
          aria-label="Event status"
          value={status}
          onChange={(e) => change({ status: e.target.value })}
        >
          {Object.entries(filters).map(([key, [name]]) => (
            <option key={key} value={key}>
              {name}
            </option>
          ))}
        </select>
      </div>
      <p className="mb-4">
        {matches.length} {matches.length === 1 ? "event" : "events"}
      </p>
      <EventList events={matches} />
    </>
  );
}
function Reports({ events }) {
  const [params, change] = useSearchParams();
  const event =
    events.find((e) => String(e.id) === params.get("event")) ||
    events.find((e) => !past(e)) ||
    events[0];
  return (
    <>
      <Header
        title="Event bookings"
        subtitle="Review confirmed and cancelled bookings by event."
      />
      {event ? (
        <>
          <label>
            Select event
            <select
              className="mt-2 w-full"
              value={event.id}
              onChange={(e) => change({ event: e.target.value })}
            >
              {events.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.name} · {e.event_code}
                </option>
              ))}
            </select>
          </label>
          <Report key={event.id} id={event.id} />
        </>
      ) : (
        <p>Create an event to start tracking bookings.</p>
      )}
    </>
  );
}
function Catalog({ view }) {
  useClock();
  const Page = { dashboard: Dashboard, events: Manage, bookings: Reports }[
    view
  ];
  return (
    <Load path="/events/search">{(events) => <Page events={events} />}</Load>
  );
}
