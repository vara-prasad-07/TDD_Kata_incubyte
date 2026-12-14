# IRL frontend

[Live app](https://incubyteassessmentkata.netlify.app/) · [Backend setup](../backend/README.md) · [API reference](../backend/docs/API.md) · [Swagger UI](https://incubyte-backend-seven.vercel.app/docs)

Customers can find events by city, book seats and cancel bookings. Administrators can edit events, add seats and review bookings.

## Local setup

For a seeded demo with both account types, use the [Docker quick start](../README.md#quick-start-for-judges). For development, start the [local API](../backend/README.md#local-setup) and use Node.js 24. Run these commands from the repository root in a second terminal.

```powershell
cd frontend
npm ci
npm run dev
```

Open [localhost:5173](http://localhost:5173). Register a customer account or [create an administrator](../backend/README.md#start-the-api).

## API routing

The browser requests `/api/*` on the frontend origin. [Vite](vite.config.js) reads `IRL_API` to select the upstream server. Use an origin without `/api`.

| Command | Configuration | Default upstream |
| --- | --- | --- |
| `npm run dev` | [.env.development](.env.development) | `http://127.0.0.1:8000` |
| `npm run build` and `npm run preview` | [.env.production](.env.production) | `https://incubyte-backend-seven.vercel.app` |

**Preview uses the live API by default.** To override the target, set `IRL_API` in the terminal before starting Vite or building. Keep database credentials and JWT signing keys on the backend.

## Netlify

| Setting | Value |
| --- | --- |
| Branch | `main` |
| Base directory | `frontend` |
| Build command | `npm run build` |
| Publish directory | `dist` |

The build writes `dist/_redirects`. Netlify forwards `/api/*` to Vercel and serves `index.html` for React routes. If the browser requests `/src/main.jsx`, check that the deployment published `frontend/dist`. Rebuild after changing `IRL_API`.

## Test report

From `frontend/`, run `npm test` for Vitest, `npm run lint` for ESLint and Prettier, and `npm run build` to verify the production bundle. [CI results](https://github.com/vara-prasad-07/TDD_Kata_incubyte/actions/workflows/ci.yml)

### Chromium integration test

Configure [the test database](../backend/README.md#tests). In a dedicated PowerShell terminal under `frontend/`, point preview at the test server.

```powershell
$env:IRL_API = 'http://127.0.0.1:8012'
npm run build
npm run preview -- --port 5181 --strictPort
```

In `backend/` with the virtual environment active, run the [browser test](../backend/tests/irl_check.py). It starts the API on port 8012 and updates the [screenshots](screens/).

```powershell
python -m pip install playwright
python -m playwright install chromium
python -m pytest tests/irl_check.py -q
```

## Screenshots

| View | Desktop | Mobile |
| --- | --- | --- |
| Explore | [Events](screens/explore.png) | [Events](screens/explore-mobile.png) |
| Ticket selection | [Tickets](screens/event.png) | [Tickets](screens/event-mobile.png) |
| Checkout | [Payment](screens/checkout.png) | [Payment](screens/checkout-mobile.png) |
| Booking | [Confirmation](screens/receipt.png) | [Confirmation](screens/receipt-mobile.png) |
| Admin | [Dashboard](screens/dashboard.png) | [Dashboard](screens/dashboard-mobile.png) |

## My AI Usage

I used OpenAI Codex to implement the React screens, write component tests and check customer and administrator flows in Chromium. [Session notes](../prompts/)

## Photography

Local copies from Unsplash are linked below by asset name.

[live](https://images.unsplash.com/photo-1470229722913-7c0e2dbbafd3) · [festival](https://images.unsplash.com/photo-1459749411175-04bf5292ceea) · [concert](https://images.unsplash.com/photo-1506157786151-b8491531f063) · [sports](https://images.unsplash.com/photo-1546519638-68e109498ffc) · [theatre](https://images.unsplash.com/photo-1503095396549-807759245b35) · [conference](https://images.unsplash.com/photo-1540575467063-178a50c2df87) · [comedy](https://images.unsplash.com/photo-1478737270239-2f02b77fc618) · [workshop](https://images.unsplash.com/photo-1493106641515-6b5631de4bb9) · [classical](https://images.unsplash.com/photo-1465847899084-d164df4dedc6)
