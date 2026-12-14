import { useEffect, useState, useLayoutEffect, useRef } from "react";
import {
  Routes,
  Route,
  Link,
  NavLink,
  Navigate,
  useLocation,
  useNavigate,
} from "react-router-dom";
import {
  ArrowLeft,
  ArrowRight,
  Mail,
  Ticket,
  Compass,
  Settings2,
} from "lucide-react";
import { Checkout } from "./Checkout";
import { api, ActionLabel, Load, useAction } from "./api";
import { Explore, Detail } from "./Explore";
import { History, Receipt } from "./Bookings";
import { Profile } from "./Profile";
import { Password } from "./Password";
import { CityPicker, useCity } from "./CityPicker";
import { Workspace } from "./Workspace";

function Brand() {
  return (
    <span className="brand">
      <img src="/irl.svg" alt="" />
      IRL
    </span>
  );
}
const slides = [
  [
    "concert",
    "Life happens",
    "in real life.",
    "Find your next concert, show, or night out.",
  ],
  [
    "classical",
    "Take a seat.",
    "Feel every note.",
    "Discover live performances near you.",
  ],
  ["sports", "Be there", "for the roar.", "Catch the action from the stands."],
];
function Showcase() {
  const [i, set] = useState(0);
  const [photo, title, accent, copy] = slides[i];
  return (
    <aside
      className="showcase"
      style={{ backgroundImage: "url(/photos/" + photo + ".jpg)" }}
    >
      <Brand />
      <div className="relative">
        <h2>
          {title}
          <br />
          <em>{accent}</em>
        </h2>
        <p>{copy}</p>
        <div className="spread mt-9">
          <div className="dots">
            {slides.map(([name], j) => (
              <button
                key={name}
                aria-label={"Show " + name}
                aria-pressed={i === j}
                onClick={() => set(j)}
              />
            ))}
          </div>
          <div className="flex gap-3">
            <button
              className="circle"
              aria-label="Previous slide"
              onClick={() => set((i + 2) % 3)}
            >
              <ArrowLeft />
            </button>
            <button
              className="circle"
              aria-label="Next slide"
              onClick={() => set((i + 1) % 3)}
            >
              <ArrowRight />
            </button>
          </div>
        </div>
      </div>
    </aside>
  );
}
function Auth({ onLogin, expired }) {
  const signup = useLocation().pathname === "/signup";
  const nav = useNavigate();
  const { busy, error, run } = useAction();
  function submit(e) {
    e.preventDefault();
    const { email, password, confirm } = Object.fromEntries(
      new FormData(e.currentTarget),
    );
    run(async () => {
      if (signup && password !== confirm)
        throw Error("Passwords do not match.");
      const body = { email: email.trim(), password };
      if (signup) await api("/auth/register", "POST", body);
      const result = await api("/auth/login", "POST", body);
      nav("/", { replace: true });
      onLogin(result.access_token, signup);
    });
  }
  return (
    <main className="auth">
      <Showcase />
      <section className="authSide">
        <div className="authBox">
          <Brand />
          <h1>{signup ? "Create your account" : "Welcome back"}</h1>
          <p>
            {signup
              ? "Discover live events and keep your tickets in one place."
              : "Sign in to discover events and manage your tickets."}
          </p>
          <form className="stack" onSubmit={submit}>
            <div>
              <label htmlFor="email">Email address</label>
              <div className="inputIcon">
                <Mail />
                <input
                  id="email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  placeholder="you@example.com"
                  required
                  maxLength={254}
                />
              </div>
            </div>
            <Password signup={signup} />
            {signup && <Password repeat signup />}
            {error ||
              (expired && (
                <p role="alert">Session expired. Please sign in again.</p>
              ))}
            <button className="primary" disabled={busy}>
              <ActionLabel busy={busy}>
                {signup ? "Create account" : "Sign in"}
                <ArrowRight />
              </ActionLabel>
            </button>
          </form>
          <div className="switch">
            {signup ? "Already have an account? " : "New to IRL? "}
            <Link to={signup ? "/login" : "/signup"}>
              {signup ? "Sign in" : "Create an account"}
            </Link>
          </div>
        </div>
        <small>© {new Date().getFullYear()} IRL</small>
      </section>
    </main>
  );
}
function SignedIn({ user, logout, welcoming }) {
  const [city, remember] = useCity(user.id);
  const catalog = <Explore city={city} onAllCities={() => remember("")} />;
  const navigate = useNavigate();
  const { pathname } = useLocation();
  if (user.is_admin && pathname === "/")
    return <Navigate to="/admin" replace />;
  if (
    user.is_admin &&
    (pathname === "/admin" || pathname.startsWith("/admin/"))
  )
    return <Workspace user={user} logout={logout} brand={<Brand />} />;
  return (
    <>
      <header>
        <div className="wrap bar">
          <Link to="/explore">
            <Brand />
          </Link>
          <CityPicker
            city={city}
            initial={
              !welcoming && (pathname === "/" || pathname === "/explore")
            }
            onChange={(value, explore) => {
              remember(value);
              if (explore) navigate("/explore");
            }}
          />
          <nav>
            <NavLink
              to="/explore"
              className={
                pathname === "/" || pathname.startsWith("/events/")
                  ? "active"
                  : undefined
              }
            >
              <Compass />
              Explore events
            </NavLink>
            <NavLink to="/bookings">
              <Ticket />
              My bookings
            </NavLink>
            {user.is_admin && (
              <NavLink to="/admin">
                <Settings2 />
                Admin dashboard
              </NavLink>
            )}
          </nav>
          <NavLink
            className="profile"
            to="/profile"
            aria-label="My profile"
            title="My profile"
          >
            <b>{user.email[0].toUpperCase()}</b>
            <span className="truncate max-w-36">
              {user.email.split("@")[0]}
            </span>
          </NavLink>
        </div>
      </header>
      <main className="wrap page">
        <Routes>
          <Route path="/" element={catalog} />
          <Route path="/explore" element={catalog} />
          <Route path="/events/:id" element={<Detail userId={user.id} />} />
          <Route
            path="/profile"
            element={<Profile user={user} logout={logout} />}
          />
          <Route path="/checkout/:id" element={<Checkout />} />
          <Route path="/bookings" element={<History />} />
          <Route path="/bookings/:id" element={<Receipt />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
      <footer>
        <div className="wrap spread">
          <Brand />© {new Date().getFullYear()} IRL
        </div>
      </footer>
    </>
  );
}
function WelcomeScreen({ message, setWelcome }) {
  const ref = useRef(null);
  useLayoutEffect(() => {
    const modal = ref.current;
    modal.showModal?.();
    // Never leave the dashboard blocked if CSS animations are disabled.
    const fallback = setTimeout(() => setWelcome(""), 2400);
    return () => {
      clearTimeout(fallback);
      modal.close?.();
    };
  }, [setWelcome]);
  return (
    <dialog
      className="welcomeScreen"
      ref={ref}
      aria-label={message}
      onCancel={() => setWelcome("")}
      onAnimationEnd={(e) => {
        if (e.target === e.currentTarget) setWelcome("");
      }}
    >
      <img
        src="/welcome-events.svg"
        alt=""
        width={480}
        height={320}
        onError={() => setWelcome("")}
      />
      <h1>{message}</h1>
    </dialog>
  );
}

export default function App() {
  const [token, set] = useState(sessionStorage.getItem("irl"));
  const [welcome, setWelcome] = useState("");
  const [revision, recheck] = useState(0);
  const [expired, expire] = useState(false);
  const { pathname } = useLocation(),
    nav = useNavigate();
  function logout() {
    sessionStorage.removeItem("irl");
    setWelcome("");
    set(null);
  }
  useEffect(() => {
    window.scrollTo?.(0, 0);
  }, [pathname]);
  useEffect(() => {
    function end() {
      logout();
      expire(true);
    }
    function refreshRole() {
      recheck((v) => v + 1);
    }
    window.addEventListener("roleChanged", refreshRole);
    window.addEventListener("expired", end);
    return () => {
      window.removeEventListener("roleChanged", refreshRole);
      window.removeEventListener("expired", end);
    };
  }, []);
  if (!token)
    return (
      <Auth
        key={pathname}
        expired={expired}
        onLogin={(t, signup) => {
          setWelcome(signup ? "Welcome to IRL" : "Welcome back");
          sessionStorage.setItem("irl", t);
          set(t);
          expire(false);
        }}
      />
    );
  return (
    <>
      {welcome && <WelcomeScreen message={welcome} setWelcome={setWelcome} />}
      <Load key={revision} path="/auth/me">
        {(user) => (
          <SignedIn
            welcoming={!!welcome}
            user={user}
            logout={() => {
              logout();
              nav("/login", { replace: true });
            }}
          />
        )}
      </Load>
    </>
  );
}
