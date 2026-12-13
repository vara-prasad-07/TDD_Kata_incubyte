import { useState, useEffect, useRef } from "react";
import { Check, ChevronDown, Globe2, MapPin, Search, X } from "lucide-react";
import { api } from "./api";
import { cities, metros, matchesCity } from "./cities";
import "./city.css";

export function useCity(userId) {
  const key = "irl:city:" + userId;
  const [city, set] = useState(() => {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  });
  function remember(value) {
    set(value);
    try {
      localStorage.setItem(key, value);
    } catch {
      /* The selection still works in memory. */
    }
  }
  return [city, remember];
}

function Choices({ city, choose, close }) {
  const dialog = useRef(null);
  const [text, setText] = useState("");
  const [active, setActive] = useState([]);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const modal = dialog.current;
    if (modal.showModal) modal.showModal();
    else modal.open = true;
    let mounted = true;
    api("/events/cities").then(
      (list) => {
        if (mounted && Array.isArray(list)) setActive(list);
      },
      () => {
        if (mounted) setFailed(true);
      },
    );
    return () => {
      mounted = false;
      modal.close?.();
    };
  }, []);
  const query = text.trim();
  const distinct = new Map();
  for (const name of [city, ...active, ...cities]) {
    if (name) distinct.set(name.toLowerCase(), name);
  }
  const names = [...distinct.values()].sort();
  const matches = names.filter((name) => matchesCity(name, query));
  function option(name) {
    return (
      <button
        type="button"
        key={name}
        aria-pressed={city?.toLowerCase() === name.toLowerCase()}
        onClick={() => choose(name)}
      >
        {name}
        {city?.toLowerCase() === name.toLowerCase() && <Check />}
      </button>
    );
  }
  return (
    <dialog
      ref={dialog}
      className="cityDialog"
      aria-labelledby="chooseCity"
      onCancel={close}
    >
      <div className="spread">
        <h2 id="chooseCity">Choose your city</h2>
        <button aria-label="Close city picker" onClick={close}>
          <X />
        </button>
      </div>
      <div className="inputIcon">
        <Search />
        <input
          type="search"
          aria-label="Search cities"
          placeholder="Search cities"
          value={text}
          onChange={(e) => setText(e.target.value)}
          autoFocus
        />
      </div>
      <button className="allCities" onClick={() => choose("")}>
        <Globe2 />
        All cities
      </button>
      <div className="cityScroll" key={query}>
        {!query && (
          <>
            <h3>Popular cities</h3>
            <div className="cityGrid popularCities">{metros.map(option)}</div>
          </>
        )}
        {failed && (
          <p>Some event locations could not be loaded. Try All cities.</p>
        )}
        <h3>{query ? "Search results" : "More cities"}</h3>
        {matches.length ? (
          <div className="cityGrid">
            {matches
              .filter((name) => query || !metros.includes(name))
              .map(option)}
          </div>
        ) : (
          <p>No cities found. Try a different spelling or browse all cities.</p>
        )}
      </div>
    </dialog>
  );
}

export function CityPicker({ city, initial, onChange }) {
  const [open, toggle] = useState(false);
  function close() {
    toggle(false);
    if (city === null) onChange("", false);
  }
  const label = city ?? "Choose city";
  return (
    <>
      <button
        className="cityTrigger"
        aria-haspopup="dialog"
        aria-label={
          city === null
            ? "Choose city"
            : "Change city: " + (city || "All cities")
        }
        onClick={() => toggle(true)}
      >
        <MapPin />
        <span>{label || "All cities"}</span>
        <ChevronDown />
      </button>
      {(open || (initial && city === null)) && (
        <Choices
          city={city}
          close={close}
          choose={(value) => {
            toggle(false);
            onChange(value, true);
          }}
        />
      )}
    </>
  );
}
