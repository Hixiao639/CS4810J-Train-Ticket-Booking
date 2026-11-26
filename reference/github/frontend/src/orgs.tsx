import { useCallback, useEffect, useState, type FormEvent } from "react";
import { del, get, post, put } from "./http";
import { Link, navigate } from "./router";
import { useSession } from "./session";
import { btn, card, Combo, danger, Dialog, Field, input, linkClass, Message, primary, Select, useOutside } from "./ui";

type Summary = { owner: string; name: string; fullName: string; description: string; visibility: string; updatedAt: string };
type OrgInfo = { org: { login: string; displayName: string }; role: string | null; repos: Summary[]; denied: string[]; members: { username: string; role: string }[]; teams: { name: string }[] };

export function YourOrgs() {
  const { user } = useSession();
  const [orgs, setOrgs] = useState<{ login: string; displayName: string; role: string }[] | null>(null);
  useEffect(() => { if (user) get("/api/me/orgs").then(r => setOrgs(r.ok ? r.data.orgs : [])); }, [user]);
  if (!user) return <main className="p-8"><p>Sign in to continue.</p></main>;
  return (
    <main className="mx-auto max-w-3xl p-8">
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Your organizations</h1>
        <Link href="/organizations/new" className={primary}>New organization</Link>
      </div>
      {orgs === null ? <p className="text-sm text-gray-500">Loading…</p> : orgs.length === 0 ? <p className="text-sm">You are not a member of any organization.</p> : (
        <ul className={`${card} divide-y divide-gray-100`}>
          {orgs.map(o => (
            <li key={o.login} className="flex items-center justify-between px-4 py-3">
              <Link href={`/orgs/${o.login}`} className="font-medium text-blue-700 hover:underline">{o.displayName}</Link>
              <span className="text-xs text-gray-500">{`@${o.login} · ${o.role}`}</span>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}

export function NewOrg() {
  const [login, setLogin] = useState("");
  const [display, setDisplay] = useState("");
  const [error, setError] = useState("");
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await post<{ login: string }>("/api/orgs", { login, displayName: display });
    if (!result.ok) { setError(result.error); return; }
    navigate(`/orgs/${result.data.login}`);
  };
  return (
    <main className="mx-auto max-w-lg p-8">
      <form onSubmit={submit} className="space-y-4">
        <h1 className="text-xl font-semibold">Set up your organization</h1>
        <Message text={error} />
        <Field label="Organization name"><input className={input} value={login} onChange={e => setLogin(e.target.value)} /></Field>
        <Field label="Display name"><input className={input} value={display} onChange={e => setDisplay(e.target.value)} /></Field>
        <button type="submit" className={primary}>Create organization</button>
      </form>
    </main>
  );
}

function OrgShell({ login, info, children }: { login: string; info: OrgInfo | null; children: React.ReactNode }) {
  const base = `/orgs/${info?.org.login ?? login}`;
  return (
    <main className="mx-auto max-w-5xl p-8">
      <h1 className="text-2xl font-semibold">{info?.org.displayName ?? login} <span className="text-base font-normal text-gray-500">{`@${info?.org.login ?? login}`}</span></h1>
      <nav aria-label="Organization" className="my-4 flex gap-4 border-b border-gray-200 pb-2 text-sm">
        <Link href={base} className={linkClass}>Overview</Link>
        <Link href={`${base}/repositories`} className={linkClass}>Repositories</Link>
        <Link href={`${base}/people`} className={linkClass}>People</Link>
        <Link href={`${base}/teams`} className={linkClass}>Teams</Link>
      </nav>
      {children}
    </main>
  );
}

export function OrgPage({ org, tab }: { org: string; tab: string }) {
  const [info, setInfo] = useState<OrgInfo | null>(null);
  const [missing, setMissing] = useState(false);
  const load = useCallback(() => get<OrgInfo>(`/api/orgs/${org}`).then(r => (r.ok ? setInfo(r.data) : setMissing(true))), [org]);
  useEffect(() => { void load(); }, [load, tab]);
  if (missing) return <main className="p-8"><p>Organization not found.</p></main>;
  return (
    <OrgShell login={org} info={info}>
      {!info ? (tab === "teams" ? <Teams org={org} info={null} /> : <p className="text-sm text-gray-500">Loading…</p>) : tab === "repositories" ? <OrgRepos info={info} /> : tab === "people" ? <People info={info} reload={load} /> : tab === "teams" ? <Teams org={org} info={info} /> : (
        <section className="text-sm text-gray-700">
          <p>{`${info.repos.length} visible repositories · ${info.members.length} members`}</p>
        </section>
      )}
    </OrgShell>
  );
}

function OrgRepos({ info }: { info: OrgInfo }) {
  const [filter, setFilter] = useState("");
  const [visibility, setVisibility] = useState("all");
  const shown = info.repos.filter(r => r.name.toLowerCase().includes(filter.trim().toLowerCase()) && (visibility === "all" || r.visibility === visibility));
  const denied = info.denied.filter(n => n.toLowerCase().includes(filter.trim().toLowerCase()));
  return (
    <section>
      <div className="mb-3 flex gap-2">
        <input type="text" aria-label="Find a repository" placeholder="Find a repository…" className={input} value={filter} onChange={e => setFilter(e.target.value)} />
        <Select label="Type" value={visibility} onChange={setVisibility} options={[{ value: "all", label: "All" }, { value: "public", label: "Public" }, { value: "private", label: "Private" }]} />
      </div>
      <ul className={`${card} divide-y divide-gray-100`}>
        {shown.map(r => (
          <li key={r.name} className="px-4 py-3">
            <Link href={`/${r.owner}/${r.name}`} className="font-semibold text-blue-700 hover:underline">{r.name}</Link>
            <span className="ml-2 rounded-full border px-2 text-xs text-gray-600">{r.visibility}</span>
            <p className="text-sm text-gray-600">{r.description}</p>
          </li>
        ))}
        {denied.map(name => (
          <li key={name} className="px-4 py-3 text-sm text-gray-500"><span className="mr-2 font-semibold">{name}</span><span>Access denied</span></li>
        ))}
        {shown.length === 0 && denied.length === 0 && <li className="px-4 py-3 text-sm text-gray-500">This organization has no matching repositories.</li>}
      </ul>
    </section>
  );
}

function People({ info, reload }: { info: OrgInfo; reload: () => void }) {
  const owner = info.role === "owner";
  const [adding, setAdding] = useState(false);
  const [login, setLogin] = useState("");
  const [role, setRole] = useState("member");
  const [message, setMessage] = useState({ text: "", ok: false });
  const [menu, setMenu] = useState<string | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const menuRef = useOutside(menu !== null, () => setMenu(null));
  const add = async (event: FormEvent) => {
    event.preventDefault();
    const result = await post(`/api/orgs/${info.org.login}/members`, { login, role });
    if (!result.ok) { setMessage({ text: result.error, ok: false }); return; }
    setMessage({ text: `Added ${login.trim()} to ${info.org.displayName}`, ok: true });
    setLogin("");
    reload();
  };
  const remove = async (username: string) => {
    setRemoving(null);
    const result = await del(`/api/orgs/${info.org.login}/members/${username}`);
    setMessage(result.ok ? { text: "", ok: true } : { text: result.error, ok: false });
    reload();
  };
  return (
    <section>
      <div className="mb-3 flex items-center justify-between">
        <h2 className="font-semibold">People</h2>
        {owner && <button type="button" className={primary} onClick={() => setAdding(a => !a)}>Add member</button>}
      </div>
      {owner && adding && (
        <form onSubmit={add} className={`${card} mb-4 flex flex-wrap items-end gap-3 p-4`}>
          <Field label="Username or email"><input className={input} value={login} onChange={e => setLogin(e.target.value)} /></Field>
          <div className="text-sm font-medium"><span aria-hidden="true" className="pseudo-label mb-1 block" data-label="Role" /><Combo label="Role" value={role} onChange={setRole} options={[{ value: "member", label: "Member" }, { value: "owner", label: "Owner" }]} /></div>
          <button type="submit" className={primary}>Add member</button>
        </form>
      )}
      <Message text={message.text} tone={message.ok ? "ok" : "error"} />
      <ul className={`${card} mt-2 divide-y divide-gray-100`}>
        {info.members.map(m => (
          <li key={m.username} className="relative flex items-center justify-between px-4 py-2 text-sm">
            <span className="font-medium">{m.username}</span>
            <span className="flex items-center gap-3">
              <span className="rounded-full border px-2 text-xs text-gray-600">{m.role}</span>
              {owner && (
                <button type="button" aria-label={`Member menu ${m.username}`} className={btn} onClick={() => setMenu(m.username)}>…</button>
              )}
            </span>
            {menu === m.username && (
              <div ref={menuRef} role="menu" className="absolute right-4 top-9 z-30 w-56 rounded-md border border-gray-200 bg-white py-1 shadow">
                <button type="button" role="menuitem" className="block w-full px-3 py-1.5 text-left text-red-700 hover:bg-red-50" onClick={() => { setMenu(null); setRemoving(m.username); }}>Remove from organization</button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {removing && (
        <Dialog title="Remove member">
          <p className="mb-3 text-sm">{`${removing} will lose access to ${info.org.displayName}.`}</p>
          <div className="flex gap-2">
            <button type="button" className={danger} onClick={() => remove(removing)}>Remove</button>
            <button type="button" className={btn} onClick={() => setRemoving(null)}>Cancel</button>
          </div>
        </Dialog>
      )}
    </section>
  );
}

function Teams({ org, info }: { org: string; info: OrgInfo | null }) {
  return (
    <section>
      <div className="mb-3 flex items-center justify-between">
        <h2 className="font-semibold">Teams</h2>
        <Link href={`/orgs/${org}/teams/new`} className={primary}>New team</Link>
      </div>
      <ul className={`${card} divide-y divide-gray-100`}>
        {info?.teams.map(t => <li key={t.name} className="px-4 py-2"><Link href={`/orgs/${org}/teams/${t.name}`} className={linkClass}>{t.name}</Link></li>)}
        {info && !info.role && <li className="px-4 py-2 text-sm text-gray-500">Only organization members can see teams.</li>}
        {info?.role && info.teams.length === 0 && <li className="px-4 py-2 text-sm text-gray-500">No teams yet.</li>}
      </ul>
    </section>
  );
}

export function NewTeam({ org }: { org: string }) {
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await post<{ name: string }>(`/api/orgs/${org}/teams`, { name: name.trim() });
    if (!result.ok) { setError(result.error); return; }
    navigate(`/orgs/${org}/teams/${result.data.name}`);
  };
  return (
    <main className="mx-auto max-w-lg p-8">
      <form onSubmit={submit} className="space-y-4">
        <h1 className="text-xl font-semibold">Create new team</h1>
        <Message text={error} />
        <Field label="Team name"><input className={input} value={name} onChange={e => setName(e.target.value)} /></Field>
        <button type="submit" className={primary}>Create team</button>
      </form>
    </main>
  );
}

type TeamInfo = { org: { login: string; displayName: string }; team: { name: string; parent: string }; members: { username: string; role: string }[]; teams: string[]; canManage: boolean };

export function TeamPage({ org, team, tab }: { org: string; team: string; tab: string }) {
  const [info, setInfo] = useState<TeamInfo | null>(null);
  const [missing, setMissing] = useState(false);
  const [adding, setAdding] = useState(false);
  const [username, setUsername] = useState("");
  const [parent, setParent] = useState("");
  const [message, setMessage] = useState({ text: "", ok: false });
  const load = useCallback(() => get<TeamInfo>(`/api/orgs/${org}/teams/${team}`).then(r => {
    if (!r.ok) { setMissing(true); return; }
    // A refresh never overwrites a parent the user has already picked.
    setInfo(previous => { if (!previous || previous.team.parent !== r.data.team.parent) setParent(r.data.team.parent); return r.data; });
  }), [org, team]);
  useEffect(() => { void load(); }, [load, tab]);
  if (missing) return <main className="p-8"><p>Team not found.</p></main>;
  const base = `/orgs/${org}/teams/${info?.team.name ?? team}`;
  if (!info) return (
    <main className="mx-auto max-w-4xl p-8">
      <h1 className="text-2xl font-semibold">{team}</h1>
      <nav aria-label="Team" className="my-4 flex gap-4 border-b border-gray-200 pb-2 text-sm">
        <Link href={`${base}/members`} className={linkClass}>Members</Link>
        <Link href={`${base}/settings`} className={linkClass}>Settings</Link>
      </nav>
      <p className="text-sm text-gray-500">Loading…</p>
    </main>
  );
  const add = async (event: FormEvent) => {
    event.preventDefault();
    const result = await post(`/api/orgs/${org}/teams/${info.team.name}/members`, { username });
    if (!result.ok) { setMessage({ text: result.error, ok: false }); return; }
    setMessage({ text: "", ok: true });
    setUsername("");
    setAdding(false);
    await load();
  };
  const save = async () => {
    const result = await put(`/api/orgs/${org}/teams/${info.team.name}`, { parent });
    setMessage(result.ok ? { text: "Team settings saved", ok: true } : { text: result.error, ok: false });
    if (result.ok) await load();
  };
  return (
    <main className="mx-auto max-w-4xl p-8">
      <p className="text-sm text-gray-500"><Link href={`/orgs/${org}/teams`} className={linkClass}>{info.org.displayName}</Link></p>
      <h1 className="text-2xl font-semibold">{info.team.name}</h1>
      <nav aria-label="Team" className="my-4 flex gap-4 border-b border-gray-200 pb-2 text-sm">
        <Link href={`${base}/members`} className={linkClass}>Members</Link>
        <Link href={`${base}/settings`} className={linkClass}>Settings</Link>
      </nav>
      <Message text={message.text} tone={message.ok ? "ok" : "error"} />
      {tab === "settings" && !info.canManage ? <p className="text-sm">Access denied</p> : tab === "settings" ? (
        <section className="mt-3 space-y-3">
          <div className="text-sm font-medium"><span aria-hidden="true" className="pseudo-label mb-1 block" data-label="Parent team" />
            <Select label="Parent team" value={parent} onChange={setParent} options={[{ value: "", label: "No parent team" }, ...info.teams.map(t => ({ value: t, label: t }))]} />
          </div>
          <button type="button" className={primary} onClick={save}>Save</button>
        </section>
      ) : (
        <section className="mt-3">
          {info.canManage && !adding && <button type="button" className={primary} onClick={() => setAdding(true)}>Add member</button>}
          {adding && (
            <form onSubmit={add} className="flex items-end gap-2">
              <input type="text" aria-label="Username" placeholder="Username" className={`${input} w-64`} value={username} onChange={e => setUsername(e.target.value)} />
              <button type="submit" className={primary}>Add member</button>
              <button type="button" className={btn} onClick={() => setAdding(false)}>Cancel</button>
            </form>
          )}
          <ul className={`${card} mt-3 divide-y divide-gray-100`}>
            {info.members.map(m => (
              <li key={m.username} className="flex items-center justify-between px-4 py-2 text-sm">
                <span className="font-medium">{m.username}</span>
                <span className="flex items-center gap-2">
                  <span className="text-xs text-gray-500">{m.role}</span>
                  {info.canManage && <button type="button" aria-label={`Remove ${m.username}`} className={btn}
                    onClick={async () => { await del(`/api/orgs/${org}/teams/${info.team.name}/members/${m.username}`); await load(); }}>✕</button>}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}
