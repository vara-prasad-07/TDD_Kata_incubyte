# IRL

IRL is a React, Tailwind CSS and Vite ticket booking SPA for the [FastAPI backend](../backend/README.md). Users register, discover events, choose quantities, review confirmations and cancel upcoming bookings. Administrators can manage inventory, edit event details, inspect booking totals and browse customer bookings by status.

## Run locally

Use Node.js 22.12+ and npm. Follow the backend README to configure PostgreSQL, create tables and set the JWT key. From the repository root, start FastAPI in one terminal.

```powershell
cd backend
python -m uvicorn main:app --reload
```

To populate a local development database, optionally run `python sample_events.py` from backend. It inserts seven fictional events and skips existing sample codes. It does not create accounts. Register through the app. To create an administrator, run `python create_admin.py` from backend. Supply a new email address and enter the password at the hidden prompts. The script hashes the password and leaves existing accounts unchanged. Public registration always creates a customer.

In another terminal, start the frontend.

```powershell
cd frontend
npm ci
npm run dev
```

Open [IRL](http://localhost:5173). Vite forwards /api to http://127.0.0.1:8000 by default. Vite reads `IRL_API` from `.env.development` for `npm run dev` and `.env.production` for `npm run build` and `npm run preview`. Set an origin without `/api` in your shell or Netlify to override it. Restart Vite or rebuild after changes.

Netlify builds from `frontend` with `npm run build` and publishes `dist`. The generated `_redirects` proxies `/api/*` to Vercel before serving `index.html` for React routes. Preview uses the live API by default. Keep database and JWT credentials on the backend only.

## Roles and navigation

After login or reload, IRL fetches `GET /api/auth/me`. An administrator lands on `/admin`. A customer sees the event catalog. The server independently checks admin permissions for protected operations. If it rejects an admin operation for insufficient permissions, IRL reloads the account role.

The dashboard shows upcoming inventory and the next event's confirmed ticket count and booking value. Select a metric to filter the event list. Use Bookings to choose an event and filter by status. Customer view opens the catalog under the same account. Admin dashboard returns to management.

[Dashboard](screens/dashboard.png) ? [Mobile dashboard](screens/dashboard-mobile.png) ? [Event controls](screens/event-admin-mobile.png) ? [Bookings report](screens/report.png)

## Interface

[Sign in](screens/login.png) / [Welcome](screens/welcome.png) / [Mobile welcome](screens/welcome-mobile.png) · [Mobile sign in](screens/mobile.png) · [Explore](screens/explore.png) / [Featured carousel](screens/carousel.png) / [Mobile carousel](screens/carousel-390.png) · [Mobile explore](screens/explore-mobile.png) · [Ticket selection](screens/event.png) / [mobile](screens/event-mobile.png) · [Booking progress](screens/booking-progress.png) · [Confirmation](screens/receipt.png) / [mobile](screens/receipt-mobile.png) · [Bookings](screens/wallet.png) / [Cancellation](screens/cancellation-progress.png) · [Admin](screens/admin.png)

All event reads require a session. The token lives in sessionStorage. The app uses browser-local times and assumes USD as in the references. Search includes past events per the API. The booking list joins the user's records with the event catalog because the history endpoint returns event IDs only. The API provides no images, so local photographs illustrate event categories. Only public/assets ships with the app.

## Test report

- `npm test` passed 22 Vitest tests covering ticket totals, booking limits, payloads, search filters, registration, sign-out, session expiry role-based routing, restricted access and switching views.
- `npm run build` passed.
- One Chromium integration test passed against FastAPI and an isolated PostgreSQL test schema. It exercises registration, venue search, booking, cancellation, admin login, creation, seat addition, editing, deletion and booking review. It checks checkout and receipt widths from 320 to 1920 pixels, checks responsive placement of ticket-success.svg and ticket-cancelled.svg and captures screenshots.

To reproduce the browser check, configure TEST_DATABASE_URL as described in the backend README. Keep ports 5181 and 8012 free. In frontend run the following in a dedicated PowerShell terminal.

```powershell
$env:IRL_API = 'http://127.0.0.1:8012'
npm run build
npm run preview -- --port 5181 --strictPort
```

In backend run the following with the development dependencies installed.

```powershell
python -m pip install playwright
python -m playwright install chromium
python -m pytest tests/irl_check.py -q
```

## My AI Usage

OpenAI Codex inspected the supplied UI references, assessment and API contracts, wrote initial tests, built the React screens, and exercised customer and administrator paths in Chromium. Codex also implemented the local administrator setup and the role-specific dashboard, then tested both roles with FastAPI. Browser testing helped verify that the client sent valid payloads to FastAPI and that layouts fit desktop and mobile widths. The production build caught a font import that the component tests did not load. Currency and illustrative imagery remain interface choices because the API has no corresponding fields.

## Photography

Local copies from Unsplash are linked below by asset name.

[live](https://images.unsplash.com/photo-1470229722913-7c0e2dbbafd3) · [festival](https://images.unsplash.com/photo-1459749411175-04bf5292ceea) · [concert](https://images.unsplash.com/photo-1506157786151-b8491531f063) · [sports](https://images.unsplash.com/photo-1546519638-68e109498ffc) · [theatre](https://images.unsplash.com/photo-1503095396549-807759245b35) · [conference](https://images.unsplash.com/photo-1540575467063-178a50c2df87) · [comedy](https://images.unsplash.com/photo-1478737270239-2f02b77fc618) · [workshop](https://images.unsplash.com/photo-1493106641515-6b5631de4bb9) · [classical](https://images.unsplash.com/photo-1465847899084-d164df4dedc6)
