import { useState, useEffect } from "react";
import { RefreshCw, Check, Plus } from "lucide-react";
import { api } from "./api";

function localTime(d) {
  return new Date(+d - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}

export function eventBody(form, event) {
  const { start_date, hour, minute, ...body } = Object.fromEntries(
    new FormData(form),
  );
  const issues = {};
  for (const input of form.elements) {
    if (!input.required) continue;
    const key = input.name;
    if (!input.value.trim()) issues[key] = "This field is required.";
    else if (input.type === "number") {
      if (input.valueAsNumber < 0) issues[key] = "Value cannot be negative.";
      else if (!input.validity.valid || /e/i.test(input.value))
        issues[key] =
          key === "ticket_price"
            ? "Use up to two decimals and a maximum of $9,999,999,999.99."
            : "Enter a whole number up to 2,147,483,647.";
    }
  }
  if (!event) body.seats_available = Number(body.seats_available);
  const local = start_date + "T" + hour + ":" + minute;
  if (start_date && start_date < localTime(new Date()).slice(0, 10))
    issues.start_date = "Choose today or a later date.";
  if (start_date && hour && minute) {
    const unchanged = event && localTime(new Date(event.starts_at)) === local;
    const date = new Date(unchanged ? event.starts_at : local);
    if (!(date > new Date()) || localTime(date) !== local)
      issues.minute = "Choose a future local time.";
    else body.starts_at = unchanged ? event.starts_at : date.toISOString();
  }
  return { body, issues };
}

function Field({ label, name, errors, as: Control = "input", ...props }) {
  const error = errors[name];
  return (
    <div className="eventField">
      <label htmlFor={name}>{label}</label>
      <Control
        id={name}
        name={name}
        required
        aria-invalid={!!error}
        aria-describedby={error ? name + "-error" : undefined}
        {...props}
      />
      {error && (
        <small role="alert" id={name + "-error"}>
          {error}
        </small>
      )}
    </div>
  );
}

function Start({ event, errors }) {
  const [now, tick] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => tick(new Date()), 10000);
    return () => clearInterval(timer);
  }, []);
  const initial = event ? localTime(new Date(event.starts_at)) : "";
  const [day, setDay] = useState(initial.slice(0, 10));
  const [hour, setHour] = useState(initial.slice(11, 13));
  const [minute, setMinute] = useState(initial.slice(14));
  const today = localTime(now).slice(0, 10);
  const earliest =
    day === today ? now.getHours() * 60 + now.getMinutes() + 1 : 0;
  function choices(count, disabled) {
    return (
      <>
        <option value="">--</option>
        {Array.from({ length: count }, (_, i) => {
          const label = String(i).padStart(2, "0");
          return (
            <option key={i} disabled={disabled(i)}>
              {label}
            </option>
          );
        })}
      </>
    );
  }
  return (
    <>
      <Field
        label="Start date"
        name="start_date"
        errors={errors}
        type="date"
        min={today}
        max="9999-12-31"
        value={day}
        onChange={(e) => {
          setDay(e.target.value);
          setHour("");
          setMinute("");
        }}
      />
      <div className="grid grid-cols-2 gap-2">
        <Field
          label="Hour"
          name="hour"
          errors={errors}
          as="select"
          value={hour}
          onChange={(e) => {
            setHour(e.target.value);
            setMinute("");
          }}
          disabled={!day}
          children={choices(24, (i) => i * 60 + 59 < earliest)}
        />
        <Field
          label="Minute"
          name="minute"
          errors={errors}
          as="select"
          value={minute}
          disabled={!hour}
          onChange={(e) => setMinute(e.target.value)}
          children={choices(60, (i) => Number(hour) * 60 + i < earliest)}
        />
      </div>
    </>
  );
}

function Categories({ event, errors }) {
  const [value, change] = useState(event?.category || "");
  const [tags, setTags] = useState([]);
  const [draft, create] = useState("");
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    api("/events/categories?include_past=true").then(
      (data) => {
        if (active && Array.isArray(data)) setTags(data);
      },
      () => {
        if (active) setFailed(true);
      },
    );
    return () => {
      active = false;
    };
  }, []);
  const names = [...new Set([...tags, draft].filter(Boolean))];
  const query = value.trim().toLowerCase();
  const match = names.find((tag) => tag.toLowerCase() === query);
  return (
    <div className="sm:col-span-2">
      <Field
        label="Category"
        name="category"
        placeholder="Find or create a category"
        maxLength={50}
        errors={errors}
        value={value}
        onChange={(e) => change(e.target.value)}
        onBlur={() => {
          if (match) change(match);
        }}
      />
      <div className="tagChoices">
        {names.map(
          (tag, index) =>
            tag.toLowerCase().includes(query) && (
              <button
                key={tag}
                type="button"
                style={{ "--hue": (255 + index * 137) % 360 }}
                aria-pressed={tag === match}
                onClick={() => change(tag)}
              >
                {tag === match && <Check />}
                {tag}
              </button>
            ),
        )}
        {query && !match && (
          <button
            type="button"
            onClick={() => {
              create(value.trim());
              change(value.trim());
            }}
          >
            <Plus />
            Create “{value.trim()}”
          </button>
        )}
      </div>
      {failed && (
        <p>Couldn’t load categories. Enter a category name to continue.</p>
      )}
    </div>
  );
}

function Picture({ event, picture, setPicture }) {
  const source = picture.data === undefined ? event?.image_url : picture.data;
  function choose(e) {
    const file = e.target.files[0];
    if (!file) return;
    e.target.value = "";
    if (
      file.size > 3 * 1024 * 1024 ||
      !["image/jpeg", "image/png", "image/webp"].includes(file.type)
    ) {
      setPicture({
        ...picture,
        error: "Choose a JPEG, PNG or WebP up to 3 MiB.",
      });
      return;
    }
    const reader = new FileReader();
    setPicture({ ...picture, loading: true });
    reader.onload = () => setPicture({ data: reader.result });
    reader.onerror = () =>
      setPicture({ ...picture, error: "Could not read this file." });
    reader.readAsDataURL(file);
  }
  return (
    <div className="eventField eventPicture sm:col-span-2">
      <label htmlFor="photo">Event photo (optional)</label>
      <input
        id="photo"
        type="file"
        accept="image/jpeg,image/png,image/webp"
        disabled={picture.loading}
        onChange={choose}
      />
      <p>JPEG, PNG or WebP · Up to 3 MiB and 16 megapixels</p>
      {picture.error && <small role="alert">{picture.error}</small>}
      {source && <img src={source} alt="Event preview" />}
      {(source || picture.error) && (
        <button
          type="button"
          disabled={picture.loading}
          onClick={() =>
            setPicture(picture.error ? { data: picture.data } : { data: null })
          }
        >
          {picture.error ? "Dismiss" : "Remove photo"}
        </button>
      )}
    </div>
  );
}

function suffix() {
  return crypto
    .getRandomValues(new Uint32Array(1))[0]
    .toString(16)
    .padStart(8, "0")
    .toUpperCase();
}

export function EventFields({ event, errors, picture, setPicture }) {
  const [name, setName] = useState(event?.name || "");
  const [code, regenerate] = useState(suffix);
  const prefix =
    name
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .toUpperCase()
      .replace(/[^A-Z0-9]+/g, "-")
      .slice(0, 32)
      .replace(/^-|-$/g, "") || "IRL";
  return (
    <>
      <Field
        name="name"
        label="Event name"
        maxLength={200}
        errors={errors}
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <div className="codeField">
        <Field
          name="event_code"
          label="Event code"
          errors={errors}
          maxLength={50}
          {...(event
            ? { defaultValue: event.event_code }
            : { readOnly: true, value: prefix + "-" + code })}
        />
        {!event && (
          <button
            type="button"
            aria-label="Regenerate code"
            title="Regenerate code"
            onClick={() => regenerate(suffix())}
          >
            <RefreshCw />
          </button>
        )}
      </div>
      <div className="sm:col-span-2">
        <Field
          name="venue"
          label="Venue"
          maxLength={255}
          errors={errors}
          defaultValue={event?.venue}
        />
      </div>
      <Categories event={event} errors={errors} />
      <div className="sm:col-span-2 grid sm:grid-cols-2 gap-3">
        <p className="sm:col-span-2">Local time · 24-hour clock</p>
        <Start event={event} errors={errors} />
      </div>
      <Field
        name="ticket_price"
        label="Ticket price ($)"
        type="number"
        min="0"
        max="9999999999.99"
        step="0.01"
        defaultValue={event?.ticket_price}
        errors={errors}
      />
      {!event && (
        <Field
          name="seats_available"
          label="Available seats"
          type="number"
          min="0"
          max="2147483647"
          errors={errors}
        />
      )}
      <Picture event={event} picture={picture} setPicture={setPicture} />
    </>
  );
}
