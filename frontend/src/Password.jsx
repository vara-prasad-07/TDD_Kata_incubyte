import { useState } from "react";
import { Eye, EyeOff, LockKeyhole } from "lucide-react";

export function Password({
  repeat,
  signup,
  label = repeat ? "Confirm password" : "Password",
  name = repeat ? "confirm" : "password",
  disabled = false,
  autoFocus = false,
}) {
  const [show, toggle] = useState(false);

  return (
    <div>
      <label htmlFor={name}>{label}</label>
      <div className="inputIcon">
        <LockKeyhole />
        <input
          id={name}
          name={name}
          disabled={disabled}
          autoFocus={autoFocus}
          type={show ? "text" : "password"}
          required
          minLength={signup ? 6 : 1}
          maxLength={128}
          autoComplete={signup ? "new-password" : "current-password"}
          placeholder={
            repeat
              ? "Re-enter your password"
              : signup
                ? "At least 6 characters"
                : "Enter your password"
          }
        />
        <button
          type="button"
          aria-label={(show ? "Hide " : "Show ") + label.toLowerCase()}
          onClick={() => toggle(!show)}
        >
          {show ? <EyeOff /> : <Eye />}
        </button>
      </div>
    </div>
  );
}
