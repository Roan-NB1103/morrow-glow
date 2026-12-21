import { useEffect, useState } from "react";
import { SECTIONS, sectionOf } from "./sections";

function useHash(): string {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const update = () => {
      setHash(window.location.hash);
    };
    window.addEventListener("hashchange", update);
    return () => {
      window.removeEventListener("hashchange", update);
    };
  }, []);
  return hash;
}

export function App() {
  const current = sectionOf(useHash());
  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="top">
        <span className="brand">morrow-glow</span>
        <span className="mode">local demo · read only</span>
      </header>
      <div className="frame">
        <nav aria-label="Screens">
          <ul>
            {SECTIONS.map((s) => (
              <li key={s.id}>
                <a href={`#/${s.id}`} aria-current={s.id === current.id ? "page" : undefined}>
                  {s.label}
                  {s.ready ? null : <span className="planned"> (planned)</span>}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <main id="main" tabIndex={-1}>
          <h1>{current.label}</h1>
          {current.ready ? null : <p>This screen is planned for the application frame.</p>}
        </main>
      </div>
    </>
  );
}
