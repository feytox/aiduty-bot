import { Link, Outlet } from "react-router";

export function Layout() {
  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="wordmark">
          shrt<span>/</span>
        </Link>
        <nav className="topnav">
          <a href="/swagger" target="_blank" rel="noreferrer">
            api
          </a>
        </nav>
      </header>
      <main>
        <Outlet />
      </main>
    </div>
  );
}
