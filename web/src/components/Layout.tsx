import { NavLink, Outlet } from "react-router-dom";
import styles from "./Layout.module.css";

export const DISCLAIMER =
  "Advisory only. Follow police and district administration instructions.";

export default function Layout() {
  return (
    <>
      <header className={styles.header}>
        <div className={styles.bar}>
          <NavLink to="/" className={styles.brand}>
            Pahadi Plan B
          </NavLink>
          <nav className={styles.nav} aria-label="Main">
            <NavLink to="/setup">Plan a trip</NavLink>
            <NavLink to="/trip/fam-manali-dec26">Demo trip</NavLink>
          </nav>
        </div>
      </header>
      <main className={styles.main}>
        <Outlet />
      </main>
      <footer className={styles.footer}>{DISCLAIMER}</footer>
    </>
  );
}
