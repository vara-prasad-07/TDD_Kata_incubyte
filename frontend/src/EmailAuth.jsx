import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ArrowRight, Mail, ArrowLeft, Timer } from "lucide-react";
import { api, useAction, ActionLabel } from "./api";
import { Password } from "./Password";
import "./emailAuth.css";

function Email({ initial }) {
  return (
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
          defaultValue={initial}
        />
      </div>
    </div>
  );
}

function CodeEntry({ email, recovery, onVerified, onBack }) {
  const [code, setCode] = useState("");
  const input = useRef(null);
  const [start, restart] = useState(Date.now);
  const [now, tick] = useState(Date.now);
  const [sent, notify] = useState(false);
  const { run, busy, error } = useAction();
  const elapsed = Math.max(0, Math.floor((now - start) / 1000));
  const left = Math.max(0, 300 - elapsed);
  const wait = Math.max(0, 30 - elapsed);
  useEffect(() => {
    const timer = setInterval(() => tick(Date.now()), 500);
    return () => clearInterval(timer);
  }, []);
  function submit(e) {
    e.preventDefault();
    if (!left || code.length !== 6) return;
    run(async () => {
      const endpoint = recovery
        ? "/auth/verify-reset-code"
        : "/auth/verify-email";
      try {
        onVerified(await api(endpoint, "POST", { email, code }));
      } catch (err) {
        input.current?.select();
        throw err;
      }
    });
  }
  function resend() {
    run(async () => {
      await api(
        recovery ? "/auth/forgot-password" : "/auth/resend-code",
        "POST",
        { email },
      );
      setCode("");
      restart(Date.now());
      notify(true);
      input.current?.focus();
    });
  }
  return (
    <>
      <h1>{recovery ? "Check your email" : "Verify your email"}</h1>
      <p className="codeHint">
        {recovery
          ? "If an account exists, a six-digit code will arrive at "
          : "Enter the six-digit code sent to "}
        <b>{email}</b>.
      </p>
      <form className="stack codeForm" onSubmit={submit}>
        <div>
          <label htmlFor="otp">Verification code</label>
          <input
            ref={input}
            id="otp"
            name="code"
            className="otp"
            autoFocus
            autoComplete="one-time-code"
            inputMode="numeric"
            required
            pattern="[0-9]{6}"
            placeholder="000000"
            readOnly={busy}
            value={code}
            onChange={(e) =>
              setCode(e.target.value.replace(/[^0-9]/g, "").slice(0, 6))
            }
          />
          <span className="codeTime">
            <Timer size={16} />
            {left
              ? "Code expires in " +
                Math.floor(left / 60) +
                ":" +
                String(left % 60).padStart(2, "0")
              : "Code expired. Request another code."}
          </span>
        </div>
        {error ||
          (sent && <p role="status">Code requested. Use the latest email.</p>)}
        <button
          className="primary"
          disabled={busy || code.length !== 6 || !left}
        >
          <ActionLabel busy={busy}>
            {recovery ? "Verify code" : "Verify email"}
            <ArrowRight />
          </ActionLabel>
        </button>
        <button
          type="button"
          className="authText"
          disabled={busy || wait > 0}
          onClick={resend}
        >
          {wait ? "Resend code in " + wait + "s" : "Resend code"}
        </button>
      </form>
      <div className="switch">
        <button
          type="button"
          disabled={busy}
          className="authText"
          onClick={onBack}
        >
          Change email
        </button>
      </div>
    </>
  );
}

function NewPassword({ email, token, onRestart }) {
  const nav = useNavigate();
  const { run, busy, error } = useAction();
  function submit(e) {
    e.preventDefault();
    const { password, confirm } = Object.fromEntries(
      new FormData(e.currentTarget),
    );
    run(async () => {
      if (password !== confirm) throw Error("Passwords do not match.");
      await api("/auth/reset-password", "POST", {
        email,
        reset_token: token,
        new_password: password,
        confirm_password: confirm,
      });
      nav("/login", { replace: true, state: { updated: true, email } });
    });
  }
  return (
    <>
      <h1>Choose a new password</h1>
      <p>Resetting your password will sign you out on all devices.</p>
      <form className="stack" onSubmit={submit}>
        <Password signup label="New password" autoFocus />
        <Password repeat signup />
        {error}
        <button className="primary" disabled={busy}>
          <ActionLabel busy={busy}>Reset password</ActionLabel>
        </button>
      </form>
      <div className="switch">
        <button
          className="authText"
          type="button"
          disabled={busy}
          onClick={onRestart}
        >
          Start again
        </button>
      </div>
    </>
  );
}

export function EmailAuth({ onLogin, expired }) {
  const { pathname, state } = useLocation();
  const signup = pathname === "/signup";
  const recovery = pathname === "/forgot-password";
  const nav = useNavigate();
  const [demo, setDemo] = useState(false);
  useEffect(() => {
    if (signup) return;
    let active = true;
    api("/auth/options").then(
      (data) => {
        if (active) setDemo(data.email_verification === false);
      },
      () => {
        /* The backend still enforces its own policy. */
      },
    );
    return () => {
      active = false;
    };
  }, [signup]);
  const [email, challenge] = useState("");
  const [token, grant] = useState("");
  const { run, busy, error } = useAction();
  function complete(result) {
    if (recovery) {
      grant(result.reset_token);
      return;
    }
    nav("/", { replace: true });
    onLogin(result.access_token, signup || Boolean(email));
  }
  function submit(e) {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.currentTarget));
    const address = data.email.trim();
    run(async () => {
      if (signup && data.password !== data.confirm)
        throw Error("Passwords do not match.");
      if (recovery) {
        await api("/auth/forgot-password", "POST", { email: address });
        challenge(address);
        return;
      }
      const body = { email: address, password: data.password };
      if (signup) {
        const registration = await api("/auth/register", "POST", body);
        if (registration.verification_required !== false) {
          challenge(address);
          return;
        }
      }
      try {
        complete(await api("/auth/login", "POST", body));
      } catch (err) {
        if (err.status !== 403) throw err;
        await api("/auth/resend-code", "POST", { email: address });
        challenge(address);
      }
    });
  }
  if (demo && recovery)
    return (
      <>
        <h1>Local demo</h1>
        <p>
          Email recovery is off. Sign in with your password or create a new
          account.
        </p>
        <div className="switch">
          <Link to="/login">Back to sign in</Link>
        </div>
      </>
    );
  if (token)
    return (
      <NewPassword
        email={email}
        token={token}
        onRestart={() => {
          grant("");
          challenge("");
        }}
      />
    );
  if (email)
    return (
      <CodeEntry
        email={email}
        recovery={recovery}
        onVerified={complete}
        onBack={() => challenge("")}
      />
    );
  return (
    <>
      <h1>
        {recovery
          ? "Forgot password?"
          : signup
            ? "Create your account"
            : "Welcome back"}
      </h1>
      {state?.updated ? (
        <p role="status">Password updated. Sign in with your new password.</p>
      ) : (
        <p>
          {recovery
            ? "Enter your account email to request a reset code."
            : signup
              ? "Discover live events and keep your tickets in one place."
              : "Sign in to discover events and manage your tickets."}
        </p>
      )}
      <form className="stack" onSubmit={submit}>
        <Email initial={state?.email} />
        {!recovery && <Password signup={signup} />}
        {signup && <Password repeat signup />}
        {demo && <p>Local demo · No email verification required.</p>}
        {!demo && !signup && !recovery && (
          <Link className="authText forgotLink" to="/forgot-password">
            Forgot password?
          </Link>
        )}
        {error ||
          (expired && !signup && !recovery && !state?.updated && (
            <p role="alert">Session expired. Please sign in again.</p>
          ))}
        <button className="primary" disabled={busy}>
          <ActionLabel busy={busy}>
            {recovery ? "Send code" : signup ? "Create account" : "Sign in"}
            <ArrowRight />
          </ActionLabel>
        </button>
      </form>
      <div className="switch">
        {recovery ? (
          <Link to="/login" className="authText">
            <ArrowLeft size={16} /> Back to sign in
          </Link>
        ) : (
          <>
            {signup ? "Already have an account? " : "New to IRL? "}
            <Link to={signup ? "/login" : "/signup"}>
              {signup ? "Sign in" : "Create an account"}
            </Link>
          </>
        )}
      </div>
    </>
  );
}
