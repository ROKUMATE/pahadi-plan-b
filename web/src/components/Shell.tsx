import { NavLink, Outlet, useMatch } from "react-router-dom";
import Logo from "./Logo";
import Ridges from "./Ridges";

export const DISCLAIMER =
  "Advisory only. Follow police and district administration instructions.";
export const DEMO_TRIP = "fam-manali-dec26";

const CREDITS: [string, string][] = [
  ["Open-Meteo", "https://open-meteo.com/"],
  ["NDMA SACHET", "https://sachet.ndma.gov.in/"],
  ["OpenStreetMap", "https://www.openstreetmap.org/copyright"],
  ["Esri", "https://www.esri.com/"],
];

function navClass({ isActive }: { isActive: boolean }) {
  return `rounded-control px-3 py-1.5 text-[13px] font-medium transition-colors ${
    isActive ? "bg-white/[0.06] text-snow" : "text-muted hover:text-snow"
  }`;
}

/** Page frame: slim nav, the ridge texture and the footer. On the dashboard (/trip/:id) the frame
 * is exactly one screen tall on desktop and the footer collapses to one line. */
export default function Shell() {
  const dashboard = useMatch("/trip/:id") !== null;
  return (
    <div className="relative flex min-h-dvh flex-col">
      <Ridges className="pointer-events-none fixed inset-x-0 bottom-0 z-0 h-[42vh] w-full" />
      <header className="relative z-20 h-12 shrink-0 border-b border-line bg-night/70 backdrop-blur-md">
        <div className="mx-auto flex h-full max-w-[1280px] items-center justify-between px-5">
          <NavLink
            to="/"
            className="flex items-center gap-2.5 text-[15px] font-semibold tracking-tight"
          >
            <Logo />
            Pahadi Plan B
          </NavLink>
          <nav aria-label="Main" className="flex items-center gap-1">
            <NavLink to={`/trip/${DEMO_TRIP}`} className={navClass}>
              Live demo
            </NavLink>
            <NavLink to="/new" className={navClass}>
              Plan a trip
            </NavLink>
          </nav>
        </div>
      </header>

      <main
        className={`relative z-10 flex-1 ${dashboard ? "lg:h-[calc(100dvh-5.25rem)] lg:flex-none lg:overflow-hidden" : ""}`}
      >
        <Outlet />
      </main>

      {dashboard ? (
        <footer className="relative z-10 flex shrink-0 flex-col items-center justify-center gap-x-2 gap-y-0.5 border-t border-line px-5 py-2 text-center text-[11.5px] text-muted sm:h-9 sm:flex-row sm:py-0">
          <span>{DISCLAIMER}</span>
          <span aria-hidden="true" className="hidden sm:inline">
            ·
          </span>
          <span>Data: Open-Meteo, NDMA SACHET, OpenStreetMap, Esri</span>
        </footer>
      ) : (
        <footer className="relative z-10 border-t border-line">
          <div className="mx-auto flex max-w-[1280px] flex-col gap-2 px-5 py-6 text-[13px] text-muted md:flex-row md:items-center md:justify-between">
            <p className="font-medium text-snow/80">{DISCLAIMER}</p>
            <p>
              Data:{" "}
              {CREDITS.map(([name, href], i) => (
                <span key={name}>
                  {i > 0 && ", "}
                  <a
                    href={href}
                    className="underline decoration-line-strong underline-offset-2 hover:text-snow"
                  >
                    {name}
                  </a>
                </span>
              ))}
            </p>
          </div>
        </footer>
      )}
    </div>
  );
}
