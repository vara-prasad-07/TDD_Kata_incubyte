import { it, expect, vi, afterEach } from "vitest";
import {
  render,
  screen,
  cleanup,
  fireEvent,
  act,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import App from "./App";
import { total, closed, searchParams } from "./events";

window.scrollTo = vi.fn();
const event = {
  id: 1,
  name: "After Hours",
  category: "Concert",
  event_code: "A",
  venue: "Hall",
  starts_at: "2099-01-02T18:00:00Z",
  ticket_price: "10.15",
  seats_available: 2,
};
afterEach(() => {
  cleanup();
  sessionStorage.clear();
  localStorage.clear();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
function start(path, responses) {
  sessionStorage.setItem("irl", "token");
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url) =>
      Response.json(
        responses[url] ?? { email: "me@example.com", is_admin: false },
      ),
    ),
  );
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  return userEvent.setup();
}
it("uses exact cents even for large orders", () => {
  expect(total("10.15", 3)).toBe("30.45");
  expect(total("9999999999.99", 10000000)).toBe("99999999999900000.00");
});
it("blocks past events and empty inventory", () => {
  expect(closed(event)).toBeFalsy();
  expect(closed({ ...event, seats_available: 0 })).toBe("Sold out");
  expect(closed({ ...event, starts_at: "2001-01-01" })).toBe("Event started");
});
it("keeps free events and trims search filters", () => {
  const params = searchParams({
    name: "  After ",
    venue: " ",
    max_price: "0",
    date_to: "2030-05-01",
  });
  expect(params.get("name")).toBe("After");
  expect(params.has("venue")).toBe(false);
  expect(params.get("max_price")).toBe("0");
  expect(new Date(params.get("date_to")).getHours()).toBe(23);
});
it("shows the IRL loader until the event arrives", async () => {
  start("/events/1", { "/api/events/1": event });
  expect(screen.getByAltText("Loading").getAttribute("src")).toBe(
    "/irl-loader.svg",
  );
  await screen.findByRole("button", { name: "Add ticket" });
  expect(screen.queryByAltText("Loading")).toBeNull();
});
function checkoutData(seconds = 300) {
  const now = Date.now();
  return {
    event,
    id: 4,
    status: "active",
    tickets: 2,
    total_price: "20.30",
    server_time: new Date(now).toISOString(),
    expires_at: new Date(now + seconds * 1000).toISOString(),
  };
}
it("limits quantity and sends only the selected count", async () => {
  const user = start("/events/1", {
    "/api/events/1": event,
    "/api/events/1/reserve": { id: 4 },
    "/api/checkout/4": checkoutData(),
    "/api/checkout/4/pay": { booking_id: 4 },
    "/api/bookings/4": {
      id: 4,
      event,
      status: "confirmed",
      booked_at: event.starts_at,
      total_price: "20.30",
      tickets: 2,
    },
  });
  await user.click(await screen.findByRole("button", { name: "Add ticket" }));
  expect(screen.getByRole("button", { name: "Add ticket" }).disabled).toBe(
    true,
  );
  expect(screen.queryByAltText("Booking successful")).toBeNull();
  await user.click(screen.getByText("Book tickets"));
  await screen.findByRole("heading", { name: "Checkout" });
  expect(screen.queryByText("Payment successful!")).toBeNull();
  await user.click(screen.getByLabelText(/Wallet/));
  await user.click(screen.getByRole("button", { name: /Pay .*20.30/ }));
  expect(fetch).toHaveBeenCalledWith(
    "/api/checkout/4/pay",
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ method: "wallet" }),
    }),
  );
  await screen.findByText("Payment successful!");
  expect(screen.queryByText("Booking confirmed")).toBeNull();
  const animation = screen.queryByAltText("Booking successful");
  expect(animation).not.toBeNull();
  expect(animation.getAttribute("src")).toBe("/ticket-success.svg");
  expect(animation.width).toBe(420);
  expect(document.querySelector("video")).toBeNull();
  // jsdom does not run CSS animations. Exercise the fallback timer.
  vi.useFakeTimers();
  try {
    fireEvent.load(animation);
    act(() => vi.advanceTimersByTime(2500));
    expect(screen.queryByText("Booking confirmed")).toBeNull();
    act(() => vi.advanceTimersByTime(1000));
  } finally {
    vi.useRealTimers();
  }
  await screen.findByText("Booking confirmed");
  expect(screen.queryByAltText("Booking successful")).toBeNull();
  expect(fetch).toHaveBeenCalledWith(
    "/api/events/1/reserve",
    expect.objectContaining({ method: "POST", body: '{"tickets":2}' }),
  );
});
it("hides admin controls for customers", async () => {
  start("/", {
    "/api/events/categories": ["Concert"],
    "/api/events?page=1": page([event]),
  });
  await screen.findAllByText(event.name);
  expect(screen.queryByText("Manage events")).toBeNull();
});
it("handles expired sessions without exposing private data", async () => {
  sessionStorage.setItem("irl", "expired");
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json({ detail: "Unauthorized" }, { status: 401 }),
    ),
  );
  render(
    <MemoryRouter initialEntries={["/bookings"]}>
      <App />
    </MemoryRouter>,
  );
  await screen.findByText("Session expired. Please sign in again.");
  expect(sessionStorage.getItem("irl")).toBeNull();
  expect(screen.queryByText("My bookings")).toBeNull();
});
it("prevents mismatched passwords from reaching registration", async () => {
  const user = userEvent.setup();
  vi.stubGlobal("fetch", vi.fn());
  render(
    <MemoryRouter initialEntries={["/signup"]}>
      <App />
    </MemoryRouter>,
  );
  await user.type(screen.getByLabelText("Email address"), "user@example.com");
  await user.type(screen.getByLabelText("Password"), "example1");
  await user.type(screen.getByLabelText("Confirm password"), "example2");
  await user.click(screen.getByText("Create account"));
  await screen.findByText("Passwords do not match.");
  expect(fetch.mock.calls.some(([, req]) => req.method === "POST")).toBe(false);
});
it("disables booking when seats sell out", async () => {
  start("/events/1", { "/api/events/1": { ...event, seats_available: 0 } });
  expect(
    (await screen.findByRole("button", { name: "Sold out" })).disabled,
  ).toBe(true);
});
it("returns to sign-in after logout and clears the token", async () => {
  const user = start("/", {
    "/api/events/categories": ["Concert"],
    "/api/events?page=1": page([]),
  });
  await screen.findByText("No upcoming events");
  await user.click(screen.getByText("me"));
  await user.click(screen.getByText("Sign out"));
  expect(sessionStorage.getItem("irl")).toBeNull();
  await screen.findByText("Welcome back");
});
const admin = { email: "admin@example.com", is_admin: true };
it("opens the dashboard for an admin and links to the event manager", async () => {
  const user = start("/", {
    "/api/auth/me": admin,
    "/api/admin/events/dashboard": {
      items: [event],
      upcoming: 1,
      week: 1,
      available: 2,
      sold: 0,
    },
    "/api/events/search?page=1&status=all": page([event]),
    "/api/events/categories": ["Concert"],
    "/api/events?page=1": page([event]),
    "/api/admin/events/1/summary": {
      confirmed_tickets: 3,
      seats_available: 2,
      confirmed_booking_value: "30.45",
      cancelled_tickets: 0,
    },
  });
  await screen.findByRole("heading", { name: "Dashboard" });
  await user.click(screen.getByRole("link", { name: "Manage events" }));
  await screen.findByRole("heading", { name: "Manage events" });
  await user.click(screen.getByRole("link", { name: "New event" }));
  await screen.findByLabelText("Available seats");
});
it("redirects customer requests for admin URLs without fetching admin data", async () => {
  start("/admin/bookings", {
    "/api/events/categories": ["Concert"],
    "/api/events?page=1": page([]),
  });
  await screen.findByText("No upcoming events");
  expect(fetch.mock.calls.some(([url]) => url.includes("/admin/"))).toBe(false);
  expect(screen.queryByText("Dashboard")).toBeNull();
});
it("keeps a separate customer view for administrators", async () => {
  const user = start("/admin", {
    "/api/auth/me": admin,
    "/api/admin/events/dashboard": {
      items: [],
      upcoming: 1,
      week: 1,
      available: 2,
      sold: 0,
    },
    "/api/events/search?page=1&status=all": page([]),
    "/api/events/categories": ["Concert"],
    "/api/events?page=1": page([]),
  });
  await user.click(await screen.findByRole("link", { name: "Customer view" }));
  await screen.findByText("No upcoming events");
  await user.click(screen.getByRole("link", { name: "Admin dashboard" }));
  await screen.findByRole("heading", { name: "Dashboard" });
});

it.each(["confirmed", "cancelled"])(
  "does not celebrate a %s booking opened from history",
  async (status) => {
    start("/bookings/4", {
      "/api/bookings/4": {
        id: 4,
        event,
        status,
        booked_at: event.starts_at,
        total_price: "10.15",
        tickets: 1,
      },
    });
    await screen.findByText("Booking " + status);
    expect(screen.queryByAltText("Booking successful")).toBeNull();
  },
);
it("uses a static check when the customer prefers reduced motion", async () => {
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
  const user = start("/events/1", {
    "/api/events/1": event,
    "/api/events/1/reserve": { id: 4 },
    "/api/checkout/4": checkoutData(),
    "/api/checkout/4/pay": { booking_id: 4 },
    "/api/bookings/4": {
      id: 4,
      event,
      status: "confirmed",
      booked_at: event.starts_at,
      total_price: "10.15",
      tickets: 1,
    },
  });
  await screen.findByText("1 ticket \u00d7 $10.15");
  await user.click(screen.getByText("Book tickets"));
  await user.click(await screen.findByRole("button", { name: /Pay / }));
  await screen.findByText("Booking confirmed");
  expect(screen.queryByAltText("Booking successful")).toBeNull();
  expect(document.querySelector(".successMark svg")).not.toBeNull();
});
it("holds the neutral loader for a slow request and returns to checkout on failure", async () => {
  const user = start("/events/1", { "/api/events/1": event });
  const confirm = await screen.findByText("Book tickets");
  let finish;
  fetch.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  await user.click(confirm);
  await screen.findByText("Reserving your seats\u2026");
  expect(screen.queryByAltText("Booking successful")).toBeNull();
  expect(screen.queryByText("Booking confirmed")).toBeNull();
  expect(confirm.disabled).toBe(true);
  finish(Response.json({ detail: "Not enough seats" }, { status: 409 }));
  await screen.findByText("Not enough seats");
  expect(document.querySelector(".bookingProgress")).toBeNull();
  expect(screen.getByText("Book tickets").disabled).toBe(false);
});
it.each([true, false])(
  "only animates a successful cancellation (success %s)",
  async (success) => {
    const user = start("/bookings", {
      "/api/bookings/me?group=upcoming&page=1": {
        ...page([
          {
            id: 4,
            event_id: 1,
            event,
            tickets: 1,
            total_price: "10.15",
            status: "confirmed",
          },
        ]),
        counts: { upcoming: 1, past: 0, cancelled: 0 },
      },
    });
    await screen.findByText("After Hours");
    const dialog = document.querySelector("dialog");
    dialog.showModal = () => dialog.setAttribute("open", "");
    dialog.close = () => dialog.removeAttribute("open");
    await user.click(screen.getByRole("button", { name: "Cancel booking" }));
    let respond;
    fetch.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          respond = resolve;
        }),
    );
    await user.click(dialog.querySelector(".danger"));
    await screen.findByText(/Cancelling your booking/);
    expect(screen.queryByAltText("Ticket cancelled")).toBeNull();
    if (success)
      fetch.mockResolvedValueOnce(
        Response.json({
          ...page([]),
          counts: { upcoming: 0, past: 0, cancelled: 1 },
        }),
      );
    respond(
      success
        ? Response.json({ id: 4, status: "cancelled" })
        : Response.json({ detail: "Event has started" }, { status: 409 }),
    );
    if (!success) {
      await screen.findByText("Event has started");
      expect(screen.queryByAltText("Ticket cancelled")).toBeNull();
      expect(screen.getByText("Upcoming (1)")).toBeTruthy();
      return;
    }
    const img = await screen.findByAltText("Ticket cancelled");
    expect(img.getAttribute("src")).toBe("/ticket-cancelled.svg");
    expect(screen.queryByAltText("Booking successful")).toBeNull();
    fireEvent.error(img);
    await screen.findByText("Booking IRL-4 cancelled.");
    expect(screen.getByText("Cancelled (1)")).toBeTruthy();
    expect(screen.queryByAltText("Ticket cancelled")).toBeNull();
  },
);
const featuredEvents = [
  event,
  { ...event, id: 2, name: "Open Air", category: "Music" },
];
it("rotates featured events, wraps around and pauses while held", async () => {
  start("/", {
    "/api/events/categories": ["Concert"],
    "/api/events?page=1": page(featuredEvents),
  });
  const banner = await screen.findByRole("region", { name: "Featured events" });
  expect(banner.querySelectorAll("button")).toHaveLength(featuredEvents.length);
  vi.useFakeTimers();
  try {
    fireEvent.pointerDown(banner, {
      pointerId: 1,
      isPrimary: true,
      button: 0,
      clientX: 120,
      clientY: 80,
    });
    act(() => vi.advanceTimersByTime(6000));
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
      event.name,
    );
    fireEvent.pointerUp(banner, {
      pointerId: 1,
      isPrimary: true,
      button: 0,
      clientX: 120,
      clientY: 80,
    });
    act(() => vi.advanceTimersByTime(5000));
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
      "Open Air",
    );
    expect(
      screen.getByRole("link", { name: "View event" }).getAttribute("href"),
    ).toBe("/events/2");
    act(() => vi.advanceTimersByTime(5000));
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
      event.name,
    );
  } finally {
    vi.useRealTimers();
  }
});
it("supports touch, keyboard and direct slide selection with reduced motion", async () => {
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
  start("/", {
    "/api/events/categories": ["Concert"],
    "/api/events?page=1": page(featuredEvents),
  });
  const banner = await screen.findByRole("region", { name: "Featured events" });
  expect(banner.querySelector(".slideStack").getAttribute("aria-live")).toBe(
    "polite",
  );
  fireEvent.pointerDown(banner, {
    pointerId: 1,
    isPrimary: true,
    button: 0,
    pointerType: "touch",
    clientX: 230,
    clientY: 100,
  });
  fireEvent.pointerUp(banner, {
    pointerId: 1,
    isPrimary: true,
    button: 0,
    pointerType: "touch",
    clientX: 65,
    clientY: 105,
  });
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
    "Open Air",
  );
  fireEvent.keyDown(banner, { key: "ArrowLeft" });
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
    event.name,
  );
  fireEvent.click(screen.getByRole("button", { name: "Show Open Air" }));
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
    "Open Air",
  );
});
it.each([false, true])(
  "shows the event welcome only after authentication (signup %s)",
  async (signup) => {
    const user = userEvent.setup();
    const responses = {
      "/api/auth/login": { access_token: "new-session" },
      "/api/auth/register": { id: 2 },
      "/api/auth/verify-email": { access_token: "new-session" },
      "/api/auth/me": { email: "guest@example.com", is_admin: false },
      "/api/events/categories": ["Concert"],
      "/api/events?page=1": page([]),
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url) => Response.json(responses[url])),
    );
    render(
      <MemoryRouter initialEntries={[signup ? "/signup" : "/login"]}>
        <App />
      </MemoryRouter>,
    );
    expect(document.querySelector(".welcomeScreen")).toBeNull();
    await user.type(
      screen.getByLabelText("Email address"),
      "guest@example.com",
    );
    await user.type(screen.getByLabelText("Password"), "example1");
    if (signup)
      await user.type(screen.getByLabelText("Confirm password"), "example1");
    await user.click(
      screen.getByRole("button", {
        name: signup ? "Create account" : "Sign in",
      }),
    );
    if (signup) {
      const code = await screen.findByLabelText("Verification code");
      expect(sessionStorage.getItem("irl")).toBeNull();
      await user.click(code);
      await user.paste("012345");
      await user.click(screen.getByRole("button", { name: "Verify email" }));
    }
    await screen.findByText("No upcoming events");
    const welcome = document.querySelector(".welcomeScreen");
    expect(welcome?.querySelector("img").getAttribute("src")).toBe(
      "/welcome-events.svg",
    );
    fireEvent.error(welcome.querySelector("img"));
    expect(document.querySelector(".welcomeScreen")).toBeNull();
  },
);
const inventoryForms = [
  ["/events/1", "Book tickets", "reserve"],
  ["/admin/1", "Add seats", "add-seats"],
];
async function openInventoryForm(path, label, action) {
  const user = start(path, {
    "/api/auth/me": admin,
    "/api/events/1": event,
    "/api/admin/events/1/bookings?page=1": { items: [], total: 0 },
  });
  const button = await screen.findByRole("button", { name: label });
  if (action === "add-seats")
    await user.type(screen.getByLabelText("Additional seats"), "1");
  return { user, button };
}
it.each(inventoryForms)(
  "reuses the key after a lost %s response",
  async (path, label, action) => {
    const { user, button } = await openInventoryForm(path, label, action);
    fetch
      .mockRejectedValueOnce(Error("offline"))
      .mockRejectedValueOnce(Error("offline"));
    await user.click(button);
    await screen.findByText(/Connection lost/);
    await user.click(button);
    const keys = fetch.mock.calls
      .filter(([url]) => url.endsWith("/" + action))
      .map(([, options]) => options.headers["Idempotency-Key"]);
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBeTruthy();
    expect(keys[1]).toBe(keys[0]);
  },
);
it.each(inventoryForms)(
  "blocks duplicate submissions on %s before React renders the busy state",
  async (path, label, action) => {
    const { button } = await openInventoryForm(path, label, action);
    const form = button.form;
    fetch.mockImplementation(() => new Promise(() => {}));
    act(() => {
      fireEvent.submit(form);
      fireEvent.submit(form);
    });
    expect(
      fetch.mock.calls.filter(([url]) => url.endsWith("/" + action)),
    ).toHaveLength(1);
  },
);
it("uses a new key when the customer changes quantity after a timeout", async () => {
  const user = start("/events/1", { "/api/events/1": event });
  const button = await screen.findByText("Book tickets");
  fetch
    .mockRejectedValueOnce(Error("timeout"))
    .mockRejectedValueOnce(Error("timeout"));
  await user.click(button);
  await screen.findByText(/Connection lost/);
  await user.click(screen.getByRole("button", { name: "Add ticket" }));
  await user.click(button);
  const keys = fetch.mock.calls
    .filter(([url]) => url.endsWith("/reserve"))
    .map(([, options]) => options.headers["Idempotency-Key"]);
  expect(new Set(keys).size).toBe(2);
});
it.each([
  ["1.0", 1, "$10.15"],
  ["1e1", 10, "$101.5"],
])(
  "checks out quantity %s as a whole ticket count",
  async (input, tickets, amount) => {
    const user = start("/events/1", {
      "/api/events/1": { ...event, seats_available: 10 },
    });
    const quantity = await screen.findByLabelText("Quantity");
    fireEvent.change(quantity, { target: { value: input } });
    expect(
      screen.getByText("Total").closest(".perforation").querySelector("strong")
        .textContent,
    ).toBe(amount);
    fetch.mockRejectedValueOnce(Error("offline"));
    await user.click(screen.getByText("Book tickets"));
    expect(fetch).toHaveBeenCalledWith(
      "/api/events/1/reserve",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ tickets }),
      }),
    );
  },
);
it("keeps checkout usable after invalid quantities and blocks invalid submits", async () => {
  start("/events/1", { "/api/events/1": event });
  const quantity = await screen.findByLabelText("Quantity");
  const confirm = screen.getByText("Book tickets");
  for (const value of ["", "0", "-1", "1.5", "3"]) {
    fireEvent.change(quantity, { target: { value } });
    expect(confirm.disabled).toBe(true);
    expect(screen.getByRole("alert").textContent).toContain("whole number");
    fireEvent.submit(quantity.form);
  }
  expect(fetch.mock.calls.some(([url]) => url.endsWith("/reserve"))).toBe(
    false,
  );
  fireEvent.change(quantity, { target: { value: "2" } });
  expect(confirm.disabled).toBe(false);
  expect(screen.queryByRole("alert")).toBeNull();
});
it("refreshes a stale checkout and waits for confirmation at the new price", async () => {
  const user = start("/events/1", {
    "/api/events/1": { ...event, revision: "old" },
  });
  const confirm = await screen.findByText("Book tickets");
  fetch
    .mockResolvedValueOnce(
      Response.json({ detail: "Review the updated price." }, { status: 409 }),
    )
    .mockResolvedValueOnce(
      Response.json({ ...event, revision: "new", ticket_price: "35.00" }),
    );
  await user.click(confirm);
  await screen.findByText("Review the updated price.");
  const bookings = () =>
    fetch.mock.calls.filter(([url]) => url.endsWith("/reserve"));
  expect(bookings()).toHaveLength(1);
  expect(bookings()[0][1].headers["Event-Revision"]).toBe("old");
  expect(screen.getAllByText("$35").length).toBeGreaterThan(0);
  fetch.mockRejectedValueOnce(Error("offline"));
  await user.click(confirm);
  expect(bookings()[1][1].headers["Event-Revision"]).toBe("new");
});

it("keeps the stale admin draft until the editor explicitly reloads", async () => {
  const user = start("/admin/1", {
    "/api/auth/me": admin,
    "/api/events/1": { ...event, revision: "old" },
    "/api/admin/events/1/bookings?page=1": { items: [], total: 0 },
  });
  await user.click(await screen.findByText("Edit event"));
  fireEvent.change(screen.getByLabelText("Venue"), {
    target: { value: "My draft" },
  });
  fetch.mockResolvedValueOnce(
    Response.json({ detail: "Event changed." }, { status: 412 }),
  );
  await user.click(screen.getByText("Save changes"));
  await screen.findByText("Event changed.");
  expect(
    fetch.mock.calls.find(([, opt]) => opt.method === "PUT")[1].headers[
      "Event-Revision"
    ],
  ).toBe("old");
  expect(screen.getByLabelText("Venue").value).toBe("My draft");
  expect(screen.getByText("Save changes").disabled).toBe(true);
  fetch.mockResolvedValueOnce(
    Response.json({ ...event, venue: "Updated hall", revision: "new" }),
  );
  await user.click(screen.getByText("Discard draft and reload"));
  await screen.findByText("Updated hall");
});

function reopenInventory(path, account = 7, details = event) {
  cleanup();
  return start(path, {
    "/api/auth/me": { ...admin, id: account },
    "/api/events/1": { ...details, revision: details.revision ?? "original" },
    "/api/admin/events/1/bookings?page=1": { items: [], total: 0 },
  });
}

function lastInventoryRequest(action) {
  return fetch.mock.calls.findLast(([url]) => url.endsWith("/" + action))[1];
}

it.each(inventoryForms)(
  "keeps the same key after refreshing %s during an in-flight POST",
  async (path, label, action) => {
    async function submit() {
      const user = reopenInventory(path);
      const button = await screen.findByText(label);
      if (action === "add-seats")
        await user.type(screen.getByLabelText("Additional seats"), "1");
      fetch.mockImplementationOnce(() => new Promise(() => {}));
      await user.click(button);
      return lastInventoryRequest(action).headers["Idempotency-Key"];
    }
    const first = await submit();
    expect(first).toBeTruthy();
    expect(await submit()).toBe(first);
  },
);

it("recovers a sold-out booking after refresh using the original revision and quantity", async () => {
  const path = "/events/1";
  let user = reopenInventory(path);
  await user.click(await screen.findByLabelText("Add ticket"));
  fetch.mockRejectedValueOnce(Error("offline"));
  await user.click(screen.getByText("Book tickets"));
  await screen.findByText(/Connection lost/);
  const original = lastInventoryRequest("reserve");
  user = reopenInventory(path, 7, {
    ...event,
    seats_available: 0,
    revision: "changed",
  });
  const retry = await screen.findByText("Retry reservation (2 tickets)");
  expect(
    fetch.mock.calls.some(([, options]) => options.method === "POST"),
  ).toBe(false);
  fetch.mockImplementationOnce(() => new Promise(() => {}));
  await user.click(retry);
  const replay = lastInventoryRequest("reserve");
  expect(replay.headers).toEqual(original.headers);
  expect(replay.body).toBe('{"tickets":2}');
});

it("isolates pending seats by account and retires the key after success", async () => {
  async function submit(id, success = false) {
    const user = reopenInventory("/admin/1", id);
    await user.type(await screen.findByLabelText("Additional seats"), "3");
    if (success) fetch.mockResolvedValueOnce(Response.json(event));
    else fetch.mockRejectedValueOnce(Error("offline"));
    await user.click(screen.getByText("Add seats"));
    if (!success) await screen.findByText(/Connection lost/);
    return lastInventoryRequest("add-seats").headers["Idempotency-Key"];
  }
  const first = await submit(7);
  expect(await submit(8)).not.toBe(first);
  expect(await submit(7, true)).toBe(first);
  expect(await submit(7)).not.toBe(first);
});

it("retires rejected requests across refresh but keeps server failures retryable", async () => {
  async function submit(status) {
    const user = reopenInventory("/events/1");
    const button = await screen.findByText("Book tickets");
    fetch.mockResolvedValueOnce(
      Response.json({ detail: "Request failed" }, { status }),
    );
    await user.click(button);
    await screen.findByText("Request failed");
    return lastInventoryRequest("reserve").headers["Idempotency-Key"];
  }
  const key = await submit(503);
  expect(await submit(409)).toBe(key);
  expect(await submit(503)).not.toBe(key);
});

it("does not send an unprotected booking when retry storage is full", async () => {
  const user = reopenInventory("/events/1");
  const button = await screen.findByText("Book tickets");
  const write = vi
    .spyOn(Storage.prototype, "setItem")
    .mockImplementation(() => {
      throw new Error("quota exceeded");
    });
  try {
    await user.click(button);
    await screen.findByText(/No request was sent/);
    expect(fetch.mock.calls.some(([url]) => url.endsWith("/reserve"))).toBe(
      false,
    );
  } finally {
    write.mockRestore();
  }
});

function page(items, total = items.length, number = 1) {
  return { items, total, page: number, page_size: 20 };
}

it("pages the event catalog and resets the page when switching sort", async () => {
  const user = start("/", {
    "/api/events/categories": ["Concert"],
    "/api/events?page=1": page([event], 21),
    "/api/events?page=2": page([{ ...event, name: "Another show" }], 21, 2),
    "/api/events?page=1&sort=low": page([{ ...event, name: "Cheapest" }], 21),
  });
  await user.click(await screen.findByRole("button", { name: "Next page" }));
  await screen.findAllByText("Another show");
  await user.selectOptions(screen.getByLabelText("Sort events"), "low");
  await screen.findAllByText("Cheapest");
  expect(screen.getByText("Page 1 of 2")).toBeTruthy();
});

it("pages booking history without downloading the event catalog", async () => {
  const booking = {
    id: 4,
    event_id: 1,
    event,
    tickets: 1,
    total_price: "10.15",
    status: "confirmed",
  };
  const counts = { upcoming: 21, past: 0, cancelled: 0 };
  const user = start("/bookings", {
    "/api/bookings/me?group=upcoming&page=1": {
      ...page([booking], 21),
      counts,
    },
    "/api/bookings/me?group=upcoming&page=2": {
      ...page([{ ...booking, id: 55 }], 21, 2),
      counts,
    },
  });
  await screen.findByText("After Hours");
  expect(fetch.mock.calls.some(([url]) => url.startsWith("/api/events"))).toBe(
    false,
  );
  await user.click(screen.getByRole("button", { name: "Next page" }));
  await screen.findByText(/IRL-55/);
  expect(screen.getByText("Upcoming (21)")).toBeTruthy();
});

it("applies an admin filter to the whole catalog and returns to page one", async () => {
  const user = start("/admin/events?page=2", {
    "/api/auth/me": admin,
    "/api/events/search?page=2&status=all": page([event], 21, 2),
    "/api/events/search?page=1&status=sold": page([
      { ...event, name: "Sold show", seats_available: 0 },
    ]),
  });
  await screen.findByText("Page 2 of 2");
  expect(screen.getByRole("button", { name: "Next page" }).disabled).toBe(true);
  await user.selectOptions(screen.getByLabelText("Event status"), "sold");
  await screen.findByText("Sold show");
  expect(screen.queryByRole("button", { name: "Next page" })).toBeNull();
});

it("event editor generates readable codes and offers existing and new categories", async () => {
  const user = start("/admin/new", {
    "/api/auth/me": admin,
    "/api/events/categories?include_past=true": ["Music", "Talks"],
  });
  await user.type(await screen.findByLabelText("Event name"), "City Lights");
  const code = screen.getByLabelText("Event code");
  expect(code.value).toMatch(/^CITY-LIGHTS-[A-Z0-9]{8}$/);
  const first = code.value;
  await user.click(screen.getByRole("button", { name: "Regenerate code" }));
  expect(code.value).not.toBe(first);
  await user.click(screen.getByRole("button", { name: "Create event" }));
  await user.click(await screen.findByRole("button", { name: "Music" }));
  const category = screen.getByLabelText("Category");
  expect(category.value).toBe("Music");
  expect(category.getAttribute("aria-invalid")).toBe("false");
  await user.clear(category);
  await user.type(category, "Poetry");
  await user.click(screen.getByRole("button", { name: /Create .*Poetry/ }));
  expect(
    screen.getByRole("button", { name: "Poetry" }).getAttribute("aria-pressed"),
  ).toBe("true");
});
it("event editor marks missing fields and blocks negatives and past times", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2030, 0, 1, 10, 32, 58));
  const user = start("/admin/new", {
    "/api/auth/me": admin,
    "/api/events/categories?include_past=true": [],
  });
  const submit = await screen.findByRole("button", { name: "Create event" });
  await user.click(submit);
  for (const label of [
    "Event name",
    "Venue",
    "Category",
    "Start date",
    "Hour",
    "Minute",
    "Ticket price ($)",
    "Available seats",
  ])
    expect(screen.getByLabelText(label).getAttribute("aria-invalid")).toBe(
      "true",
    );
  const date = screen.getByLabelText("Start date");
  const now = new Date();
  expect(date.min).toBe(
    new Date(+now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10),
  );
  fireEvent.change(date, { target: { value: date.min } });
  const hour = screen.getByLabelText("Hour");
  fireEvent.change(hour, {
    target: { value: String(now.getHours()).padStart(2, "0") },
  });
  expect(
    screen.getByLabelText("Minute").options[now.getMinutes() + 1].disabled,
  ).toBe(true);
  fireEvent.change(screen.getByLabelText("Minute"), {
    target: { value: "33" },
  });
  vi.setSystemTime(new Date(2030, 0, 1, 10, 33, 1));
  for (const label of ["Ticket price ($)", "Available seats"])
    fireEvent.change(screen.getByLabelText(label), { target: { value: "-1" } });
  await user.click(submit);
  expect(screen.getByText("Choose a future local time.")).toBeTruthy();
  expect(screen.getAllByText(/cannot be negative/i)).toHaveLength(2);
  expect(fetch.mock.calls.some(([, opts]) => opts.method === "POST")).toBe(
    false,
  );
});
it("event editor previews and removes an optional picture", async () => {
  const user = start("/admin/new", { "/api/auth/me": admin });
  const input = await screen.findByLabelText("Event photo (optional)");
  await user.upload(
    input,
    new File(["png"], "photo.png", { type: "image/png" }),
  );
  expect((await screen.findByAltText("Event preview")).src).toMatch(
    /^data:image/,
  );
  await user.click(screen.getByRole("button", { name: "Remove photo" }));
  expect(screen.queryByAltText("Event preview")).toBeNull();
});

it.each([undefined, "/api/events/1/image/randomkey"])(
  "uses only the uploaded photo on checkout (%s)",
  async (image_url) => {
    start("/events/1", { "/api/events/1": { ...event, image_url } });
    await screen.findByRole("button", { name: "Add ticket" });
    const background =
      document.querySelector(".eventPoster").style.backgroundImage;
    if (image_url) expect(background).toContain(image_url);
    else expect(background).toBe("none");
  },
);

it("opens personal cancellations from the profile icon", async () => {
  const history = {
    ...page([]),
    counts: { upcoming: 2, past: 3, cancelled: 1 },
  };
  const user = start("/events/1", {
    "/api/events/1": event,
    "/api/bookings/me?group=upcoming&page=1&page_size=1": history,
    "/api/bookings/me?group=cancelled&page=1": {
      ...history,
      items: [{ event, id: 7, tickets: 1, total_price: "10.15" }],
    },
  });
  await user.click(await screen.findByRole("link", { name: "My profile" }));
  expect(screen.getByText("me@example.com")).toBeTruthy();
  expect(
    (await screen.findByRole("link", { name: /Upcoming bookings/ }))
      .textContent,
  ).toContain("2");
  expect(
    screen.getByRole("link", { name: /Past bookings/ }).textContent,
  ).toContain("3");
  await user.click(
    await screen.findByRole("link", { name: /My cancellations/ }),
  );
  expect(
    (await screen.findByText("Cancelled (1)")).getAttribute("aria-pressed"),
  ).toBe("true");
  expect(screen.getByText("After Hours")).toBeTruthy();
});
it.each([true, false])(
  "verifies and updates the profile password for admin=%s",
  async (isAdmin) => {
    const user = start(isAdmin ? "/admin/new" : "/events/1", {
      "/api/auth/me": { ...admin, is_admin: isAdmin },
      "/api/events/1": event,
      "/api/bookings/me?group=upcoming&page=1&page_size=1": {
        ...page([]),
        counts: { upcoming: 0, past: 0, cancelled: 0 },
      },
    });
    await user.click(await screen.findByRole("link", { name: "My profile" }));
    await user.click(screen.getByRole("button", { name: "Reset password" }));
    expect(screen.queryByLabelText("New password")).toBeNull();
    const current = screen.getByLabelText("Current password");
    await user.type(current, "old-password");
    fetch.mockResolvedValueOnce(
      Response.json(
        { detail: "Current password is incorrect." },
        { status: 400 },
      ),
    );
    await user.click(screen.getByRole("button", { name: "Verify password" }));
    await screen.findByText("Current password is incorrect.");
    expect(screen.queryByLabelText("New password")).toBeNull();
    fetch.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await user.click(screen.getByRole("button", { name: "Verify password" }));
    expect(fetch.mock.calls.at(-1)[0]).toBe("/api/auth/password/verify");
    await user.type(
      await screen.findByLabelText("New password"),
      "new-password",
    );
    const confirm = screen.getByLabelText("Confirm new password");
    await user.type(confirm, "different");
    await user.click(screen.getByRole("button", { name: "Update password" }));
    await screen.findByText("Passwords do not match.");
    await user.clear(confirm);
    await user.type(confirm, "new-password");
    let finish;
    fetch.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );
    await user.click(screen.getByRole("button", { name: "Update password" }));
    expect(screen.getByText(/Updating password/)).toBeTruthy();
    const [url, opts] = fetch.mock.calls.at(-1);
    expect(url).toBe("/api/auth/password");
    expect(opts.method).toBe("PUT");
    expect(JSON.parse(opts.body)).toEqual({
      current_password: "old-password",
      new_password: "new-password",
      confirm_password: "new-password",
    });
    await act(async () => finish(Response.json({ access_token: "fresh" })));
    await screen.findByText("Password updated");
    expect(sessionStorage.getItem("irl")).toBe("fresh");
    expect(screen.queryByLabelText("New password")).toBeNull();
  },
);

it("cancelling the reset clears the current password", async () => {
  const user = start("/admin/profile", { "/api/auth/me": admin });
  await user.click(
    await screen.findByRole("button", { name: "Reset password" }),
  );
  await user.type(screen.getByLabelText("Current password"), "discard-me");
  fetch.mockResolvedValueOnce(new Response(null, { status: 204 }));
  await user.click(screen.getByRole("button", { name: "Verify password" }));
  await screen.findByLabelText("New password");
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  await user.click(screen.getByRole("button", { name: "Reset password" }));
  expect(screen.getByLabelText("Current password").value).toBe("");
  expect(screen.queryByLabelText("New password")).toBeNull();
});

it("selects a city, resets paging and keeps the city on refresh and search", async () => {
  const responses = {
    "/api/events/cities": ["Mumbai", "Navi Mumbai"],
    "/api/events/categories": ["Concert"],
    "/api/events?page=2": page([event], 21, 2),
    "/api/events/categories?city=Mumbai": ["Concert"],
    "/api/events?city=Mumbai&page=1": page([
      { ...event, name: "Marine Drive Live", city: "Mumbai" },
    ]),
    "/api/events/search?category=Concert&city=Mumbai&page=1&status=upcoming":
      page([]),
    "/api/events?page=1": page([event]),
  };
  const user = start("/explore?page=2", responses);
  await user.click(await screen.findByRole("button", { name: "Choose city" }));
  await user.type(screen.getByLabelText("Search cities"), "mumb");
  await user.click(screen.getByRole("button", { name: "Mumbai" }));
  await screen.findAllByText("Marine Drive Live");
  expect(
    screen.getByRole("button", { name: "Change city: Mumbai" }),
  ).toBeTruthy();
  cleanup();
  const again = start("/explore", responses);
  await screen.findAllByText("Marine Drive Live");
  await again.click(screen.getByRole("button", { name: "Concert" }));
  await screen.findByText("No matching events in Mumbai");
  await again.click(
    screen.getByRole("button", { name: "Change city: Mumbai" }),
  );
  await again.click(screen.getByRole("button", { name: "All cities" }));
  expect(
    await screen.findByRole("button", { name: "Change city: All cities" }),
  ).toBeTruthy();
});
it("offers Indian metro cities in the event editor", async () => {
  start("/admin/new", { "/api/auth/me": admin });
  const field = await screen.findByLabelText("City");
  expect(field.name).toBe("city");
  expect(Array.from(field.list.options, (option) => option.value)).toEqual(
    expect.arrayContaining([
      "Delhi",
      "Bengaluru",
      "Kolkata",
      "Hyderabad",
      "Chennai",
      "Pune",
      "Ahmedabad",
      "Mumbai",
    ]),
  );
});

it("offers one entry per city and a way out of empty locations", async () => {
  const user = start("/explore", {
    "/api/events/cities": ["mumbai", "Mumbai", "Kakinada"],
    "/api/events/categories": [],
    "/api/events?page=1": page([event]),
    "/api/events/categories?city=Kakinada": [],
    "/api/events?city=Kakinada&page=1": page([]),
  });
  const option = await screen.findByRole("button", { name: "Kakinada" });
  expect(screen.getAllByRole("button", { name: /^mumbai$/i })).toHaveLength(1);
  await user.click(option);
  await user.click(
    await screen.findByRole("link", { name: "Browse all cities" }),
  );
  await screen.findAllByText("After Hours");
});

it("requires confirmation before closing an event and keeps the report", async () => {
  const responses = {
    "/api/auth/me": admin,
    "/api/events/1": event,
    "/api/admin/events/1/bookings?page=1": { items: [], total: 0 },
    "/api/admin/events/1/summary": {
      confirmed_tickets: 0,
      cancelled_tickets: 2,
      seats_available: 0,
      confirmed_booking_value: "0.00",
    },
  };
  const user = start("/admin/1", responses);
  const button = await screen.findByRole("button", { name: "Cancel event" });
  const dialog = document.querySelector('dialog[aria-label="Cancel event"]');
  dialog.showModal = () => dialog.setAttribute("open", "");
  dialog.close = () => dialog.removeAttribute("open");
  await user.click(button);
  expect(fetch.mock.calls.some(([url]) => url.endsWith("/cancel"))).toBe(false);
  responses["/api/events/1"] = {
    ...event,
    cancelled_at: "2026-01-01T00:00:00Z",
    seats_available: 0,
  };
  await user.click(dialog.querySelector(".danger"));
  await screen.findByText(/Event cancelled. Ticket sales/);
  expect(
    fetch.mock.calls.some(
      ([url, init]) => url === "/api/events/1/cancel" && init.method === "POST",
    ),
  ).toBe(true);
  expect(screen.queryByText("Add seats")).toBeNull();
  await screen.findByText("Cancelled tickets");
  expect(closed(responses["/api/events/1"])).toBe("Event cancelled");
});

it("links affected customers to organizer-cancelled tickets", async () => {
  const counts = { upcoming: 0, past: 0, cancelled: 1 };
  const user = start("/bookings", {
    "/api/bookings/me?group=upcoming&page=1": {
      ...page([]),
      counts,
      affected_bookings: 1,
    },
    "/api/bookings/me?group=cancelled&page=1": {
      ...page([
        {
          id: 4,
          event,
          status: "cancelled",
          cancelled_by_event: true,
          tickets: 1,
          total_price: "10.15",
        },
      ]),
      counts,
    },
  });
  await user.click(
    await screen.findByRole("link", { name: "View cancelled tickets" }),
  );
  await screen.findByText("Event cancelled by organizer");
  expect(screen.queryByText("Cancel booking")).toBeNull();
});

it("resumes the server countdown and releases seats on cancel", async () => {
  const user = start("/checkout/4", {
    "/api/events/categories": [],
    "/api/events?page=1": page([]),
    "/api/checkout/4": checkoutData(72),
    "/api/checkout/4/cancel": { status: "cancelled" },
    "/api/events/1": event,
  });
  expect((await screen.findByRole("timer")).textContent).toMatch(/01:1[12]/);
  await user.click(screen.getByText("Cancel checkout"));
  await screen.findByText("Book tickets");
  expect(fetch).toHaveBeenCalledWith(
    "/api/checkout/4/cancel",
    expect.objectContaining({ method: "POST" }),
  );
});
it("sends expired checkouts back to the event without paying", async () => {
  start("/checkout/4", {
    "/api/checkout/4": { ...checkoutData(-1), status: "expired" },
    "/api/events/1": event,
  });
  await screen.findByText(/Your seat hold expired/);
  expect(fetch.mock.calls.some(([url]) => url.endsWith("/pay"))).toBe(false);
});
it("allows retry after a declined payment without revealing a ticket", async () => {
  const user = start("/checkout/4", { "/api/checkout/4": checkoutData() });
  const pay = await screen.findByRole("button", { name: /Pay / });
  fetch.mockResolvedValueOnce(
    Response.json({ detail: "Payment declined" }, { status: 402 }),
  );
  await user.click(pay);
  await screen.findByText("Payment declined");
  expect(screen.queryByText("Payment successful!")).toBeNull();
  expect(pay.disabled).toBe(false);
});

it("refreshes inventory when a buyer returns while seats are held elsewhere", async () => {
  const responses = { "/api/events/1": event };
  start("/events/1", responses);
  await screen.findByRole("button", { name: "Book tickets" });
  responses["/api/events/1"] = { ...event, seats_available: 0 };
  fireEvent.focus(window);
  expect(
    (await screen.findByRole("button", { name: "Sold out" })).disabled,
  ).toBe(true);
  responses["/api/events/1"] = event;
  fireEvent.focus(window);
  expect(
    (await screen.findByRole("button", { name: "Book tickets" })).disabled,
  ).toBe(false);
});

it("requires a reset code and returns to sign-in without issuing a session", async () => {
  const user = userEvent.setup();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url) => {
      if (url.endsWith("/reset-password"))
        return new Response(null, { status: 204 });
      return Response.json(
        url.endsWith("/verify-reset-code")
          ? { reset_token: "grant" }
          : { detail: "sent" },
      );
    }),
  );
  render(
    <MemoryRouter initialEntries={["/login"]}>
      <App />
    </MemoryRouter>,
  );
  await user.click(screen.getByText("Forgot password?"));
  await user.type(screen.getByLabelText("Email address"), "buyer@example.com");
  await user.click(screen.getByText("Send code"));
  await user.type(await screen.findByLabelText("Verification code"), "456123");
  await user.click(screen.getByText("Verify code"));
  await user.type(await screen.findByLabelText("New password"), "updated12");
  await user.type(screen.getByLabelText("Confirm password"), "updated12");
  await user.click(screen.getByRole("button", { name: "Reset password" }));
  await screen.findByText(/Password updated/);
  expect(sessionStorage.getItem("irl")).toBeNull();
  expect(
    fetch.mock.calls.filter(([, request]) => request.method === "POST").at(-1),
  ).toEqual([
    "/api/auth/reset-password",
    expect.objectContaining({ body: expect.stringContaining("grant") }),
  ]);
});

it("returns a pending account to verification and keeps wrong codes out of the session", async () => {
  const user = userEvent.setup();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url) => {
      if (url.endsWith("/login"))
        return Response.json({ detail: "Verify your email" }, { status: 403 });
      if (url.endsWith("/resend-code"))
        return Response.json({ detail: "Requested" }, { status: 202 });
      return Response.json(
        { detail: "Invalid or expired code." },
        { status: 400 },
      );
    }),
  );
  render(
    <MemoryRouter initialEntries={["/login"]}>
      <App />
    </MemoryRouter>,
  );
  await user.type(
    screen.getByLabelText("Email address"),
    "pending@example.com",
  );
  await user.type(screen.getByLabelText("Password"), "password1");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  const field = await screen.findByLabelText("Verification code");
  expect(screen.getByText("Resend code").disabled).toBe(false);
  expect(fetch.mock.calls.some(([url]) => url.endsWith("/resend-code"))).toBe(
    false,
  );
  await user.type(field, "a123456");
  expect(field.value).toBe("123456");
  await user.click(screen.getByText("Verify email"));
  await screen.findByText("Invalid or expired code.");
  expect(sessionStorage.getItem("irl")).toBeNull();
  await user.click(screen.getByText("Change email"));
  await screen.findByLabelText("Email address");
  expect(screen.getByLabelText("Verification code").value).toBe("");
});

it("lets judges sign up locally without a code and hides email recovery", async () => {
  const user = userEvent.setup();
  const responses = {
    "/api/auth/options": { email_verification: false },
    "/api/auth/register": { verification_required: false },
    "/api/auth/login": { access_token: "local-session" },
    "/api/auth/me": { email: "judge@example.com", is_admin: false },
    "/api/events/categories": [],
    "/api/events?page=1": page([]),
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url) => Response.json(responses[url])),
  );
  render(
    <MemoryRouter initialEntries={["/login"]}>
      <App />
    </MemoryRouter>,
  );
  await screen.findByText(/Local demo/);
  expect(screen.queryByText("Forgot password?")).toBeNull();
  await user.click(screen.getByText("Create an account"));
  await user.type(screen.getByLabelText("Email address"), "judge@example.com");
  await user.type(screen.getByLabelText("Password"), "password1");
  await user.type(screen.getByLabelText("Confirm password"), "password1");
  await user.click(screen.getByText("Create account"));
  await screen.findByText("No upcoming events");
  expect(sessionStorage.getItem("irl")).toBe("local-session");
  expect(screen.queryByLabelText("Verification code")).toBeNull();
});

it.each(["/login", "/signup"])(
  "lets a returning customer enter an existing signup code from %s",
  async (path) => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url) =>
        url.endsWith("/auth/options")
          ? Response.json({ email_verification: true })
          : Response.json({ detail: "Invalid code" }, { status: 400 }),
      ),
    );
    render(
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>,
    );
    await user.click(
      await screen.findByRole("link", { name: "Enter verification code" }),
    );
    await user.type(
      screen.getByLabelText("Email address"),
      "guest@example.com",
    );
    await user.type(screen.getByLabelText("Verification code"), "052401");
    await user.click(screen.getByRole("button", { name: "Verify email" }));
    await screen.findByText("Invalid code");
    expect(
      fetch.mock.calls
        .filter(([, req]) => req.method === "POST")
        .map(([url]) => url),
    ).toEqual(["/api/auth/verify-email"]);
  },
);
it("opens the code field even if registration responds with verification required", async () => {
  const user = userEvent.setup();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url) =>
      url.endsWith("/auth/options")
        ? Response.json({ email_verification: true })
        : Response.json(
            { detail: "Verify your email before signing in." },
            { status: 403 },
          ),
    ),
  );
  render(
    <MemoryRouter initialEntries={["/signup"]}>
      <App />
    </MemoryRouter>,
  );
  await user.type(screen.getByLabelText("Email address"), "guest@example.com");
  await user.type(screen.getByLabelText("Password"), "password1");
  await user.type(screen.getByLabelText("Confirm password"), "password1");
  await user.click(screen.getByRole("button", { name: "Create account" }));
  await screen.findByLabelText("Verification code");
  expect(screen.queryByText("Verify your email before signing in.")).toBeNull();
});
