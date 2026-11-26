import { useEffect, useState, type KeyboardEvent } from "react";
import { Link, matchRoute, navigate, useLocation } from "./router";
import { signOut, useSession } from "./session";
import { btn, danger, Dialog, primary, useOutside } from "./ui";
import { AccountSettings, Login, PasswordReset, PasswordSettings, Signup } from "./account";
import { NewOrg, NewTeam, OrgPage, TeamPage, YourOrgs } from "./orgs";
import { Home, NewRepo, SearchPage } from "./home";
import { RepoRoutes } from "./repo";

const RESERVED = new Set(["login", "signup", "password_reset", "settings", "organizations", "orgs", "new", "search"]);

/** Repository scope for the header search: the repository whose pages are open. */
function searchScope(path: string, search: string): string {
  const segs = path.split("/").filter(Boolean);
  if (segs[0] === "search") return new URLSearchParams(search).get("repo") ?? "";
  if (segs.length >= 2 && !RESERVED.has(segs[0])) return `${segs[0]}/${segs[1]}`;
  return "";
}

function Header() {
  const { user } = useSession();
  const { path, search } = useLocation();
  const [menu, setMenu] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [query, setQuery] = useState("");
  const ref = useOutside(menu, () => setMenu(false));
  useEffect(() => { setMenu(false); setQuery(path === "/search" ? new URLSearchParams(search).get("q") ?? "" : ""); }, [path, search]);
  const submit = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    const scope = searchScope(path, search);
    navigate(`/search?q=${encodeURIComponent(query)}${scope ? `&repo=${encodeURIComponent(scope)}` : ""}`);
  };
  return (
    <header className="flex items-center gap-4 bg-gray-900 px-6 py-3 text-white">
      <Link href="/" aria-label="Homepage" className="text-lg font-bold">Codehub</Link>
      <input type="search" aria-label="Search" placeholder="Type to search" value={query} onChange={e => setQuery(e.target.value)} onKeyDown={submit}
        className="w-72 rounded-md border border-gray-600 bg-gray-800 px-3 py-1 text-sm text-white placeholder-gray-400" />
      <div className="ml-auto flex items-center gap-3 text-sm">
        <Link href="/login" className="hover:underline">Sign in</Link>
        {user ? (
          <>
            <Link href="/new" className="hover:underline">New repository</Link>
            <div ref={ref} className="relative">
              <button type="button" aria-label="Account menu" aria-expanded={menu} className="rounded-full bg-gray-700 px-3 py-1" onClick={() => setMenu(m => !m)}>
                <span>{user.username}</span>
              </button>
              {menu && (
                <div className="absolute right-0 z-30 mt-2 w-56 rounded-md border border-gray-200 bg-white py-1 text-gray-900 shadow-lg">
                  <p className="px-3 py-1 text-xs text-gray-500">Signed in</p>
                  <Link href="/organizations" className="block px-3 py-1.5 hover:bg-gray-100">Your organizations</Link>
                  <Link href="/settings" className="block px-3 py-1.5 hover:bg-gray-100">Settings</Link>
                  <button type="button" className="block w-full px-3 py-1.5 text-left hover:bg-gray-100" onClick={() => { setMenu(false); setConfirming(true); }}>Sign out</button>
                </div>
              )}
            </div>
          </>
        ) : (
          <>
            <Link href="/signup" className="rounded-md border border-gray-500 px-2 py-0.5 hover:bg-gray-800">Sign up</Link>
          </>
        )}
      </div>
      {confirming && (
        <Dialog title="Sign out">
          <p className="mb-3 text-sm text-gray-900">End the current web session on this browser?</p>
          <div className="flex gap-2">
            <button type="button" className={danger} onClick={async () => { await signOut(); setConfirming(false); navigate("/"); }}>Confirm sign out</button>
            <button type="button" className={btn} onClick={() => setConfirming(false)}>Cancel</button>
          </div>
        </Dialog>
      )}
    </header>
  );
}

function Page({ path }: { path: string }) {
  let m: Record<string, string> | null;
  if (path === "/") return <Home />;
  if (path === "/login") return <Login />;
  if (path === "/signup") return <Signup />;
  if (path === "/password_reset") return <PasswordReset />;
  if (path === "/settings") return <AccountSettings />;
  if (path === "/settings/security") return <PasswordSettings />;
  if (path === "/organizations") return <YourOrgs />;
  if (path === "/organizations/new") return <NewOrg />;
  if (path === "/new") return <NewRepo />;
  if (path === "/search") return <SearchPage />;
  if ((m = matchRoute("/orgs/:org/teams/new", path))) return <NewTeam org={m.org} />;
  // Tabs of one organization, team or repository share a mounted page, so data already loaded
  // keeps rendering while the next tab refreshes it.
  if ((m = matchRoute("/orgs/:org/teams/:team", path))) return <TeamPage key={`${m.org}/${m.team}`} org={m.org} team={m.team} tab="members" />;
  if ((m = matchRoute("/orgs/:org/teams/:team/:tab", path))) return <TeamPage key={`${m.org}/${m.team}`} org={m.org} team={m.team} tab={m.tab} />;
  if ((m = matchRoute("/orgs/:org", path))) return <OrgPage key={m.org} org={m.org} tab="overview" />;
  if ((m = matchRoute("/orgs/:org/:tab", path))) return <OrgPage key={m.org} org={m.org} tab={m.tab} />;
  const segs = path.split("/").filter(Boolean).map(decodeURIComponent);
  if (segs.length >= 2) return <RepoRoutes key={`${segs[0]}/${segs[1]}`} owner={segs[0]} repo={segs[1]} rest={segs.slice(2)} />;
  if (segs.length === 1 && !RESERVED.has(segs[0])) { navigate(`/orgs/${segs[0]}`, { replace: true }); return null; }
  return <main className="p-8"><p>Page not found.</p></main>;
}

/** Remount key: organization, team and repository pages keep their state across their own tabs. */
function pageKey(path: string, search: string): string {
  const segs = path.split("/").filter(Boolean);
  if (segs[0] === "orgs") return segs[2] === "teams" && segs[3] && segs[3] !== "new" ? `team:${segs[1]}/${segs[3]}` : segs[2] === "teams" && segs[3] === "new" ? path : `org:${segs[1]}`;
  if (segs.length >= 2 && !RESERVED.has(segs[0])) return `repo:${segs[0]}/${segs[1]}`;
  return `${path}?${search}`;
}

export function App() {
  const { path, search } = useLocation();
  const { loaded } = useSession();
  return (
    <div className="min-h-screen bg-gray-50 text-gray-900">
      <Header />
      {loaded ? <Page path={path} key={pageKey(path, search)} /> : <main className="p-8 text-sm text-gray-500">Loading…</main>}
    </div>
  );
}
