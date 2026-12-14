import { Pager, pageNumber } from "./Pager";
import { useEffect, useState } from "react";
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
import { Profile } from "./Profile";
import { AdminEvent, Editor, Report } from "./Admin";
import { Load } from "./api";
import { past, poster, when, money } from "./events";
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
            <NavLink
              className="adminProfile"
              to="/admin/profile"
              aria-label="My profile"
              title="My profile"
            >
              {user.email[0].toUpperCase()}
            </NavLink>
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
          <Route
            path="/admin/profile"
            element={<Profile user={user} logout={logout} workspace />}
          />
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
            {e.image_url && <img src={e.image_url} alt="" />}
            <div>
              <b>{e.name}</b>
              <p>
                {e.venue}
                {e.city && ", " + e.city}
              </p>
            </div>
          </div>
          <div className="lineDate">{when(e.starts_at)}</div>
          <div className="linePrice">{money(e.ticket_price)}</div>
          <span
            className={
              "inventory " +
              (e.cancelled_at || past(e)
                ? "ended"
                : !e.seats_available
                  ? "sold"
                  : e.seats_available <= 10
                    ? "few"
                    : "")
            }
          >
            {e.cancelled_at
              ? "Cancelled"
              : past(e)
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
          backgroundImage: poster(
            event,
            "linear-gradient(90deg,#100b2af2,#100b2a45)",
          ),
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
          const capacity =
            s.confirmed_tickets + s.seats_available + (s.held_tickets ?? 0);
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
              <div className="spread">
                <p>Simulated payments</p>
                <b>{money(s.paid_total ?? 0)}</b>
              </div>
              <div className="spread">
                <p>Simulated refunds</p>
                <b>{money(s.refunded_total ?? 0)}</b>
              </div>
            </div>
          );
        }}
      </Load>
    </section>
  );
}
function Dashboard({ data }) {
  const upcoming = data.items;
  const metrics = [
    [CalendarDays, "Upcoming events", data.upcoming, "upcoming"],
    [CalendarClock, "Next 7 days", data.week, "week"],
    [Armchair, "Available seats", data.available, "available"],
    [TicketX, "Sold out", data.sold, "sold"],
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
const filters = {
  all: "All events",
  upcoming: "Upcoming",
  week: "Next 7 days",
  available: "Available",
  sold: "Sold out",
  past: "Past",
  cancelled: "Cancelled",
};
function Manage() {
  const [params, change] = useSearchParams();
  const [query, set] = useState(params.get("q") || "");
  const status = Object.hasOwn(filters, params.get("status"))
    ? params.get("status")
    : "all";
  const search = params.get("q") || "";
  useEffect(() => {
    if (query.trim() === search) return;
    const timer = setTimeout(
      () => change({ status, q: query.trim() }, { replace: true }),
      300,
    );
    return () => clearTimeout(timer);
  }, [query, search, change, status]);
  const request = new URLSearchParams({ page: pageNumber(params), status });
  if (search) request.set("q", search);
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
            maxLength={255}
            value={query}
            onChange={(e) => set(e.target.value)}
          />
        </div>
        <select
          aria-label="Event status"
          value={status}
          onChange={(e) => change({ status: e.target.value, q: query.trim() })}
        >
          {Object.entries(filters).map(([key, name]) => (
            <option key={key} value={key}>
              {name}
            </option>
          ))}
        </select>
      </div>
      <Load path={"/events/search?" + request}>
        {(data) => (
          <>
            <p className="mb-4">
              {data.total} {data.total === 1 ? "event" : "events"}
            </p>
            <EventList events={data.items} />
            <Pager
              data={data}
              onPage={(page) => change({ page, status, q: search })}
            />
          </>
        )}
      </Load>
    </>
  );
}
function Reports({ data }) {
  const [params, change] = useSearchParams();
  const events = data.items;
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
              onChange={(e) =>
                change({ page: data.page, event: e.target.value })
              }
            >
              {events.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.name} Â· {e.event_code}
                </option>
              ))}
            </select>
          </label>
          <Pager data={data} onPage={(page) => change({ page })} />
          <Report key={event.id} id={event.id} />
        </>
      ) : (
        <>
          <p>No events on this page.</p>
          <Pager data={data} onPage={(page) => change({ page })} />
        </>
      )}
    </>
  );
}
function Catalog({ view }) {
  const [params] = useSearchParams();
  if (view === "events") return <Manage />;
  if (view === "dashboard")
    return (
      <Load path="/admin/events/dashboard">
        {(data) => <Dashboard data={data} />}
      </Load>
    );
  return (
    <Load path={"/events/search?page=" + pageNumber(params)}>
      {(data) => <Reports data={data} />}
    </Load>
  );
}
