export function total(price, n) {
  const [whole, frac = ""] = price.split(".");
  const cents = BigInt(whole + frac.padEnd(2, "0")) * BigInt(n);
  return String(cents / 100n) + "." + String(cents % 100n).padStart(2, "0");
}
const currency = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 0,
});
export const money = (value) => currency.format(value);
export const when = (value) =>
  new Date(value).toLocaleString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
export const past = (e) => Date.parse(e.starts_at) <= Date.now();
export const closed = (e) =>
  e.cancelled_at
    ? "Event cancelled"
    : past(e)
      ? "Event started"
      : e.seats_available === 0
        ? "Sold out"
        : "";
export function searchParams(fields) {
  const p = new URLSearchParams();
  for (const [key, value] of Object.entries(fields)) {
    let v = value.trim();
    if (!v) continue;
    if (key === "date_from" || key === "date_to") {
      const date = new Date(
        v + (key === "date_from" ? "T00:00" : "T23:59:59.999"),
      );
      if (Number.isNaN(+date)) continue;
      v = date.toISOString();
    }
    p.set(key, v);
  }
  return p;
}
export function poster(event, gradient) {
  return event?.image_url ? gradient + ",url(" + event.image_url + ")" : "none";
}
