import { Pager, pageNumber } from "./Pager";
import { BookingProgress } from "./BookingProgress";
import { useState, useEffect, useRef } from "react";
import {
  Link,
  useParams,
  useSearchParams,
  useNavigate,
  useLocation,
} from "react-router-dom";
import {
  Armchair,
  ArrowRight,
  ArrowLeft,
  CalendarDays,
  MapPin,
  Search,
  SlidersHorizontal,
  Plus,
  Minus,
  Ticket,
  Star,
} from "lucide-react";
import {
  Load,
  api,
  useAction,
  useInventoryPost,
  useInventoryRefresh,
} from "./api";
import { money, when, closed, poster, total, searchParams } from "./events";

export function Meta({ event }) {
  return (
    <div className="meta">
      <span>
        <CalendarDays />
        {when(event.starts_at)}
      </span>
      <span>
        <MapPin />
        {event.venue}
        {event.city && ", " + event.city}
      </span>
    </div>
  );
}
function Feature({ events }) {
  const count = events.length;
  const [current, select] = useState(0);
  const active = current % count;
  const [reducedMotion] = useState(
    () => !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
  );
  const [held, hold] = useState(false);
  const [hidden, setHidden] = useState(document.hidden);
  const [focused, focus] = useState(false);
  const gesture = useRef(null);
  const dragged = useRef(false);
  const rotating = count > 1 && !reducedMotion && !held && !focused && !hidden;
  function step(direction) {
    select((active + direction + count) % count);
  }
  useEffect(() => {
    function visibility() {
      setHidden(document.hidden);
    }
    document.addEventListener("visibilitychange", visibility);
    return () => document.removeEventListener("visibilitychange", visibility);
  }, []);
  useEffect(() => {
    if (!rotating) return;
    const timer = setTimeout(() => select((active + 1) % count), 5000);
    return () => clearTimeout(timer);
  }, [rotating, active, count]);
  function startGesture(e) {
    if (count < 2 || e.isPrimary === false || e.button !== 0) return;
    dragged.current = false;
    gesture.current = { id: e.pointerId, x: e.clientX, y: e.clientY };
    hold(true);
    const target = e.target.closest("a,button") || e.currentTarget;
    target.setPointerCapture?.(e.pointerId);
  }
  function endGesture(e) {
    const start = gesture.current;
    if (!start || start.id !== e.pointerId) return;
    gesture.current = null;
    hold(false);
    if (e.type !== "pointerup") return;
    const dx = e.clientX - start.x;
    if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(e.clientY - start.y)) {
      dragged.current = true;
      step(dx < 0 ? 1 : -1);
    }
  }
  return (
    <section
      className="feature"
      aria-label="Featured events"
      aria-roledescription="carousel"
      onPointerDown={startGesture}
      onPointerUp={endGesture}
      onPointerCancel={endGesture}
      onLostPointerCapture={endGesture}
      onClickCapture={(e) => {
        if (dragged.current && e.detail > 0) {
          e.preventDefault();
          e.stopPropagation();
        }
      }}
      onFocus={(e) => focus(e.target.matches(":focus-visible"))}
      onBlur={() => focus(false)}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
          e.preventDefault();
          step(e.key === "ArrowRight" ? 1 : -1);
        }
      }}
    >
      {events.map(
        (event, i) =>
          event.image_url && (
            <img
              key={event.id}
              className={i === active ? "showSlide" : ""}
              src={event.image_url}
              alt=""
              draggable={false}
            />
          ),
      )}
      <div className="featureInfo">
        <div
          className="slideStack"
          aria-live={rotating ? "off" : "polite"}
          aria-atomic="true"
        >
          {events.map((event, i) => (
            <div
              key={event.id}
              className={i === active ? "showSlide" : ""}
              aria-hidden={i !== active}
            >
              <div className="eyebrow">
                <Star size={15} fill="currentColor" />
                Featured event &middot; {event.category}
              </div>
              <h1>{event.name}</h1>
              <Meta event={event} />
            </div>
          ))}
        </div>
        <div className="spread">
          <Link
            className="primary"
            draggable={false}
            to={"/events/" + events[active].id}
          >
            View event <ArrowRight />
          </Link>
          {count > 1 && (
            <div className="slideDots">
              {events.map((event, i) => (
                <button
                  key={event.id}
                  aria-label={"Show " + event.name}
                  aria-pressed={i === active}
                  onClick={() => select(i)}
                />
              ))}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
function Card({ event }) {
  const to = "/events/" + event.id;
  const status = closed(event);
  return (
    <article className="panel card">
      {event.image_url && (
        <Link aria-label={event.name} to={to}>
          <img loading="lazy" src={event.image_url} alt="" />
        </Link>
      )}
      <div className="cardBody">
        <div className="spread text-xs">
          <b className="badge">{event.category}</b>
          <span className={event.seats_available < 15 ? "low" : ""}>
            {status || event.seats_available + " left"}
          </span>
        </div>
        <h3>
          <Link to={to}>{event.name}</Link>
        </h3>
        <Meta event={event} />
        <div className="spread bottom">
          <strong>{money(event.ticket_price)}</strong>
          {status ? (
            <button disabled className="primary">
              {status}
            </button>
          ) : (
            <Link to={to} className="primary">
              Book tickets
            </Link>
          )}
        </div>
      </div>
    </article>
  );
}
function Results({ city, onAllCities, data, filtered, sort, setSort, onPage }) {
  useClock();
  const events = data.items;
  return (
    <>
      <div className="spread sectionTitle">
        <h2>
          {filtered ? "Search results" : "Upcoming events"}{" "}
          {city && "in " + city + " "}
          <small>{data.total}</small>
        </h2>
        <select
          aria-label="Sort events"
          value={sort}
          onChange={(e) => setSort(e.target.value)}
        >
          <option value="date">Date: soonest</option>
          <option value="low">Price: low to high</option>
          <option value="high">Price: high to low</option>
        </select>
      </div>
      {events.length ? (
        <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
          {events.map((e) => (
            <Card key={e.id} event={e} />
          ))}
        </div>
      ) : (
        <div className="center">
          <Ticket />
          <h3>
            {filtered ? "No matching events" : "No upcoming events"}
            {city && " in " + city}
          </h3>
          {filtered && <Link to="/explore">Clear filters</Link>}
          {city ? (
            <div className="mt-4">
              <Link className="outlineBtn" to="/explore" onClick={onAllCities}>
                Browse all cities
              </Link>
            </div>
          ) : (
            !filtered && <p>Check back for new dates.</p>
          )}
        </div>
      )}
      <Pager data={data} onPage={onPage} />
    </>
  );
}
function Catalog({ categories, city, onAllCities }) {
  const [params, set] = useSearchParams();
  const fields = Object.fromEntries(
    [...params].filter(([key]) =>
      [
        "name",
        "category",
        "venue",
        "date_from",
        "date_to",
        "min_price",
        "max_price",
      ].includes(key),
    ),
  );
  const query = searchParams(fields);
  const filtered = !!query.size;
  const [open, toggle] = useState(
    !!(
      fields.venue ||
      fields.min_price ||
      fields.max_price ||
      fields.date_from ||
      fields.date_to
    ),
  );
  const sort = ["low", "high"].includes(params.get("sort"))
    ? params.get("sort")
    : "date";
  if (city) query.set("city", city);
  query.set("page", pageNumber(params));
  if (city && filtered) query.set("status", "upcoming");
  if (sort !== "date") query.set("sort", sort);
  function update(values) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(values)) next.set(key, value);
    set(next);
  }
  function apply(form, category) {
    const next = Object.fromEntries(new FormData(form));
    if (category !== undefined) next.category = category;
    set(Object.entries(next).filter(([, v]) => v.trim()));
  }
  const form = (
    <>
      {filtered && <h1>Search events</h1>}
      <form
        key={params.toString()}
        className="search"
        onSubmit={(e) => {
          e.preventDefault();
          apply(e.currentTarget);
        }}
      >
        <div className="flex gap-3">
          <div className="inputIcon grow">
            <Search />
            <input
              aria-label="Event name"
              type="search"
              name="name"
              maxLength={200}
              defaultValue={fields.name}
              placeholder="Search by event name"
            />
          </div>
          <button
            className="outlineBtn"
            aria-expanded={open}
            type="button"
            onClick={() => toggle(!open)}
          >
            <SlidersHorizontal />
            Filters
          </button>
          <button className="primary" aria-label="Search">
            <Search />
            <span>Search</span>
          </button>
        </div>
        <div className="panel filters" hidden={!open}>
          <label>
            Venue
            <input
              name="venue"
              defaultValue={fields.venue}
              placeholder="Any venue"
              maxLength={255}
            />
          </label>
          <label>
            Category
            <input
              name="category"
              list="categories"
              defaultValue={fields.category}
              placeholder="Any category"
              maxLength={50}
            />
          </label>
          <datalist id="categories">
            {categories.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </datalist>
          {["date_from", "date_to", "min_price", "max_price"].map((key, i) => (
            <label key={key}>
              {["From", "To", "Min price ($)", "Max price ($)"][i]}
              <input
                type={i < 2 ? "date" : "number"}
                min={i < 2 ? undefined : 0}
                step={i < 2 ? 1 : 0.01}
                name={key}
                defaultValue={fields[key]}
              />
            </label>
          ))}
        </div>
        <div className="chips">
          {filtered && (
            <button type="button" onClick={() => set({})}>
              Clear filters
            </button>
          )}
          {["", ...categories].map((c) => (
            <button
              key={c}
              type="button"
              aria-pressed={(fields.category || "") === c}
              onClick={(e) => {
                const form = e.currentTarget.form;
                if (form.reportValidity()) apply(form, c);
              }}
            >
              {c || "All categories"}
            </button>
          ))}
        </div>
      </form>
    </>
  );
  return (
    <>
      {filtered && form}
      <Load
        refreshInventory
        path={(filtered ? "/events/search?" : "/events?") + query}
      >
        {(data) => {
          const featured = data.items.filter((e) => !closed(e)).slice(0, 5);
          return (
            <>
              {!filtered && data.page === 1 && featured.length > 0 && (
                <Feature events={featured} />
              )}
              {!filtered && form}
              <Results
                onAllCities={onAllCities}
                city={city}
                data={data}
                filtered={filtered}
                sort={sort}
                setSort={(sort) => update({ sort, page: 1 })}
                onPage={(page) => update({ page })}
              />
            </>
          );
        }}
      </Load>
    </>
  );
}
export function Explore({ city, onAllCities }) {
  return (
    <Load
      path={
        "/events/categories" + (city ? "?city=" + encodeURIComponent(city) : "")
      }
    >
      {(categories) => (
        <Catalog
          categories={categories}
          city={city}
          onAllCities={onAllCities}
        />
      )}
    </Load>
  );
}
function Order({ initial, userId }) {
  useClock();
  const [event, set] = useState(initial);
  const path = "/events/" + event.id;
  const { post, pending } = useInventoryPost(userId, path + "/reserve");
  const [quantity, change] = useState(() =>
    String(pending.at(-1)?.data.tickets ?? 1),
  );
  const tickets = Number(quantity);
  const valid =
    Number.isInteger(tickets) &&
    tickets > 0 &&
    tickets <= event.seats_available;
  const { busy, run, error } = useAction();
  const nav = useNavigate();
  useInventoryRefresh(!busy && path, (latest) => {
    // Only refresh inventory. Let the revision check surface any changed price
    // explicitly before the buyer accepts a different quote.
    set((current) => ({
      ...current,
      seats_available: latest.seats_available,
      cancelled_at: latest.cancelled_at,
    }));
  });
  function book(e) {
    e.preventDefault();
    if (!valid || closed(event)) return;
    submit(tickets);
  }
  function submit(tickets) {
    run(async () => {
      try {
        const hold = await post({ tickets }, event.revision);
        nav("/checkout/" + hold.id);
      } catch (err) {
        if (err.status === 409) {
          set(await api(path));
          change("1");
        }
        throw err;
      }
    });
  }
  return (
    <section className="checkout">
      {busy && <BookingProgress pendingText="Reserving your seats…" />}
      <div
        className="eventPoster"
        style={{
          backgroundImage: poster(
            event,
            "linear-gradient(0deg,#100c29fa, #150f37a6 45%, #160e321c 87%)",
          ),
        }}
      >
        <span className="eyebrow">{event.category}</span>
        <h1>{event.name}</h1>
        <Meta event={event} />
      </div>
      <form className="panel order" onSubmit={book}>
        {!busy &&
          pending.map(({ key, data }) => (
            <div key={key}>
              <p>
                We could not confirm your earlier reservation. Retry it to get
                the original result or complete the request.
              </p>
              <button
                type="button"
                className="outlineBtn"
                onClick={() => submit(data.tickets)}
              >
                Retry reservation ({data.tickets}{" "}
                {data.tickets === 1 ? "ticket" : "tickets"})
              </button>
            </div>
          ))}
        <div className="spread orderTitle">
          <h2>Your tickets</h2>
          <Ticket />
        </div>
        <div className="spread">
          <div>
            <strong>{money(event.ticket_price)}</strong> <span>per ticket</span>
          </div>
          <span className="seats">
            <Armchair />
            {event.cancelled_at
              ? "Sales closed"
              : event.seats_available + " left"}
          </span>
        </div>
        {!closed(event) && (
          <>
            <div className="spread">
              <label htmlFor="tickets">Quantity</label>
              <div className="flex items-center">
                <button
                  type="button"
                  className="outlineBtn"
                  aria-label="Remove ticket"
                  disabled={busy || tickets <= 1}
                  onClick={() => change(String(tickets - 1))}
                >
                  <Minus />
                </button>
                <input
                  id="tickets"
                  disabled={busy}
                  type="number"
                  required
                  min="1"
                  max={event.seats_available}
                  value={quantity}
                  onChange={(e) => change(e.target.value)}
                />
                <button
                  type="button"
                  className="outlineBtn"
                  aria-label="Add ticket"
                  disabled={busy || tickets >= event.seats_available}
                  onClick={() => change(String(tickets + 1))}
                >
                  <Plus />
                </button>
              </div>
            </div>
            <div className="spread perforation" aria-live="polite">
              <div>
                <b>Total</b>
                {valid && (
                  <p>
                    {tickets} {tickets === 1 ? "ticket" : "tickets"} &times;{" "}
                    {money(event.ticket_price)}
                  </p>
                )}
              </div>
              <strong>
                {valid ? money(total(event.ticket_price, tickets)) : "ï¿½"}
              </strong>
            </div>
          </>
        )}
        {!valid && !closed(event) && (
          <p role="alert">
            Choose a whole number from 1 to {event.seats_available}.
          </p>
        )}
        {error}
        <button
          className="primary"
          disabled={busy || !!closed(event) || !valid}
        >
          {closed(event) || (busy ? "Reserving�" : "Book tickets")}
        </button>
        <p className="eventCode">Event code &middot; {event.event_code}</p>
      </form>
    </section>
  );
}
export function Detail({ userId }) {
  const { state } = useLocation();
  const { id } = useParams();
  return (
    <>
      <Link className="back" to="/explore">
        <ArrowLeft />
        Back to events
      </Link>
      {state?.notice && <p role="status">{state.notice}</p>}
      <Load path={"/events/" + id}>
        {(event) => <Order key={id} initial={event} userId={userId} />}
      </Load>
    </>
  );
}
export function useClock() {
  const [, tick] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => tick((t) => t + 1), 10000);
    return () => clearInterval(timer);
  }, []);
}
