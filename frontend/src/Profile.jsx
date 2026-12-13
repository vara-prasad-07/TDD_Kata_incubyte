import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ChevronRight,
  CircleCheck,
  Clock3,
  LoaderCircle,
  LogOut,
  ShieldCheck,
  Ticket,
  TicketX,
} from "lucide-react";
import { api, Load, useAction } from "./api";
import { Password } from "./Password";
import "./profile.css";

function PasswordForm({ onCancel, onUpdated }) {
  const [current, verify] = useState("");
  const { busy, error, run } = useAction();
  function submit(e) {
    e.preventDefault();
    const fields = Object.fromEntries(new FormData(e.currentTarget));
    run(async () => {
      if (!current) {
        await api("/auth/password/verify", "POST", fields);
        verify(fields.current_password);
        return;
      }
      if (fields.new_password !== fields.confirm_password)
        throw Error("Passwords do not match.");
      if (fields.new_password === current)
        throw Error("Choose a different password.");
      const original = sessionStorage.getItem("irl");
      const result = await api("/auth/password", "PUT", {
        ...fields,
        current_password: current,
      });
      // A delayed response must never sign someone back in after logout.
      if (original && sessionStorage.getItem("irl") === original) {
        sessionStorage.setItem("irl", result.access_token);
        onUpdated();
      }
    });
  }
  return (
    <form className="passwordChange" onSubmit={submit} aria-busy={busy}>
      {current ? (
        <>
          <p className="verified">
            <CircleCheck />
            Current password verified
          </p>
          <Password
            key="new"
            label="New password"
            name="new_password"
            signup
            autoFocus
            disabled={busy}
          />
          <Password
            label="Confirm new password"
            name="confirm_password"
            signup
            repeat
            disabled={busy}
          />
          <p>Use 6 to 128 characters. Other sessions will be signed out.</p>
        </>
      ) : (
        <Password
          key="current"
          label="Current password"
          name="current_password"
          autoFocus
          disabled={busy}
        />
      )}
      {error}
      <div className="flex flex-wrap gap-3">
        <button className="primary" disabled={busy}>
          {busy ? (
            <span className="progressLabel" role="status">
              <LoaderCircle className="motion-safe:animate-spin" />
              {current ? "Updating password…" : "Verifying password…"}
            </span>
          ) : current ? (
            "Update password"
          ) : (
            "Verify password"
          )}
        </button>
        <button
          type="button"
          className="outlineBtn"
          onClick={onCancel}
          disabled={busy}
        >
          Cancel
        </button>
      </div>
    </form>
  );
}

function Security() {
  const [state, set] = useState("idle");
  return (
    <section className="panel accountPanel">
      <h2>
        <ShieldCheck />
        Password
      </h2>
      {state === "edit" ? (
        <PasswordForm
          onCancel={() => set("idle")}
          onUpdated={() => set("done")}
        />
      ) : (
        <>
          {state === "done" ? (
            <div className="passwordDone" role="status">
              <CircleCheck />
              <div>
                <strong>Password updated</strong>
                <p>You're signed in here. Other sessions have ended.</p>
              </div>
            </div>
          ) : (
            <p>Verify your current password to choose a new one.</p>
          )}
          <button className="outlineBtn" onClick={() => set("edit")}>
            Reset password
          </button>
        </>
      )}
    </section>
  );
}

function Activity() {
  return (
    <section className="panel accountPanel">
      <h2>My bookings</h2>
      <Load path="/bookings/me?group=upcoming&page=1&page_size=1">
        {({ counts }) => (
          <div className="activity">
            {[
              ["upcoming", "Upcoming bookings", Ticket],
              ["past", "Past bookings", Clock3],
              ["cancelled", "My cancellations", TicketX],
            ].map(([key, label, Icon]) => (
              <Link key={key} to={"/bookings?group=" + key}>
                <Icon />
                {label}
                <b>{counts?.[key]}</b>
                <ChevronRight />
              </Link>
            ))}
          </div>
        )}
      </Load>
    </section>
  );
}

export function Profile({ user, logout, workspace = false }) {
  return (
    <div className="accountPage">
      <h1>My profile</h1>
      <section className="panel accountIdentity">
        <span aria-hidden="true">{user.email[0].toUpperCase()}</span>
        <div>
          <strong>{user.email}</strong>
          <p>
            {user.is_admin ? "Administrator" : "Personal account"}
            {user.id && " · ID " + user.id}
          </p>
        </div>
      </section>
      {!workspace && <Activity />}
      <Security />
      {!workspace && (
        <button className="accountLogout" onClick={logout}>
          <LogOut />
          Sign out
        </button>
      )}
    </div>
  );
}
