import { canonicalCity } from "./cities";
export function localTime(d) {
  return new Date(+d - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}

export function eventBody(form, event) {
  // FormData would omit a selected option if it expired while the form was open.
  const fields = {};
  const issues = {};
  for (const input of form.elements) {
    if (!input.required) continue;
    const key = input.name;
    fields[key] = input.value.trim();
    if (!fields[key]) issues[key] = "This field is required.";
    else if (input.type === "number") {
      if (input.valueAsNumber < 0) issues[key] = "Value cannot be negative.";
      else if (!input.validity.valid || /e/i.test(input.value))
        issues[key] =
          key === "ticket_price"
            ? "Use up to two decimals and a maximum of $9,999,999,999.99."
            : "Enter a whole number up to 2,147,483,647.";
    }
  }
  const { start_date, hour, minute, ...body } = fields;
  const city = canonicalCity(form.elements.city.value);
  if (city) body.city = city;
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
