import { useEffect, useState, type FormEvent } from "react";
import { get, post } from "./http";
import { Link, navigate } from "./router";
import { useSession } from "./session";
import { card, Field, input, linkClass, Message, primary, Select } from "./ui";

type Summary = { owner: string; name: string; fullName: string; description: string; visibility: string; updatedAt: string };
type HomeData = {
  orgs: { login: string; displayName: string }[]; repos: Summary[];
  featured: { owner: string; name: string; base: string; compareHead: string | null; items: { number: number; title: string; kind: string }[]; commits: { sha: string; message: string }[] } | null;
};

export function Home() {
  const { user } = useSession();
  const [data, setData] = useState<HomeData | null>(null);
  useEffect(() => { get<HomeData>("/api/home").then(r => r.ok && setData(r.data)); }, [user]);
  if (!data) return <main className="p-8 text-sm text-gray-500">Loading…</main>;
  const f = data.featured;
  const base = f ? `/${f.owner}/${f.name}` : "";
  return (
    <main className="mx-auto grid max-w-6xl grid-cols-3 gap-6 p-8">
      <aside className="space-y-6">
        <section>
          <h2 className="mb-2 text-sm font-semibold">Organizations</h2>
          <ul className="space-y-1 text-sm">{data.orgs.map(o => <li key={o.login}><Link href={`/orgs/${o.login}`} className={linkClass}>{o.displayName}</Link></li>)}</ul>
        </section>
        <section>
          <h2 className="mb-2 text-sm font-semibold">Repositories</h2>
          <ul className="space-y-1 text-sm">
            {data.repos.map(r => (
              <li key={r.fullName} className="flex justify-between gap-2">
                <Link href={`/${r.owner}/${r.name}`} className={linkClass}>{r.name}</Link>
                <span className="truncate text-xs text-gray-500">{r.owner}</span>
              </li>
            ))}
          </ul>
        </section>
      </aside>
      <section className="col-span-2 space-y-4">
        <h1 className="text-xl font-semibold">{user ? "Dashboard" : "Welcome to Codehub"}</h1>
        {f && (
          <div className={`${card} p-4`}>
            <p className="mb-3 text-sm text-gray-600">{`Activity in ${f.owner}/${f.name}`}</p>
            <nav aria-label="Featured repository" className="mb-3 flex gap-4 text-sm">
              <Link href={`${base}/issues`} className={linkClass}>Issues</Link>
              <Link href={`${base}/pulls`} className={linkClass}>Pull requests</Link>
              {f.compareHead && <Link href={`${base}/compare?base=${encodeURIComponent(f.base)}&head=${encodeURIComponent(f.compareHead)}`} className={linkClass}>Compare</Link>}
            </nav>
            <ul className="space-y-1 text-sm">
              {f.items.map(item => (
                <li key={item.number}>
                  <span className="mr-2 text-xs text-gray-500">{item.kind === "pull" ? "PR" : "Issue"}</span>
                  <Link href={`${base}/${item.kind === "pull" ? "pull" : "issues"}/${item.number}`} className={linkClass}>{item.title}</Link>
                </li>
              ))}
            </ul>
            <h2 className="mb-1 mt-4 text-sm font-semibold">Recent history</h2>
            <ul className="space-y-1 text-sm">{f.commits.map(c => <li key={c.sha}><Link href={`${base}/commit/${c.sha}`} className={linkClass}>{c.message}</Link></li>)}</ul>
          </div>
        )}
      </section>
    </main>
  );
}

export function NewRepo() {
  const { user } = useSession();
  const [owners, setOwners] = useState<string[]>([]);
  const [form, setForm] = useState({ owner: user?.username ?? "", name: "", description: "", visibility: "public", readme: false });
  const [error, setError] = useState("");
  useEffect(() => { if (user) get("/api/me/orgs").then(r => setOwners([user.username, ...(r.ok ? r.data.orgs.filter((o: { role: string }) => o.role === "owner").map((o: { login: string }) => o.login) : [])])); }, [user]);
  if (!user) return <main className="p-8"><p>Sign in to continue.</p></main>;
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await post<{ owner: string; name: string }>("/api/repos", form);
    if (!result.ok) { setError(result.error); return; }
    navigate(`/${result.data.owner}/${result.data.name}`);
  };
  return (
    <main className="mx-auto max-w-xl p-8">
      <form onSubmit={submit} className="space-y-4" noValidate>
        <h1 className="text-xl font-semibold">Create a new repository</h1>
        <Message text={error} />
        <div className="text-sm font-medium"><span aria-hidden="true" className="pseudo-label mb-1 block" data-label="Owner" />
          <Select label="Owner" value={form.owner} onChange={v => setForm({ ...form, owner: v })} options={(owners.length ? owners : [user.username]).map(o => ({ value: o, label: o }))} />
        </div>
        <Field label="Repository name"><input className={input} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></Field>
        <Field label="Description"><input className={input} value={form.description} onChange={e => setForm({ ...form, description: e.target.value })} /></Field>
        <fieldset className="space-y-1 text-sm">
          <label className="flex items-center gap-2"><input type="radio" name="visibility" checked={form.visibility === "public"} onChange={() => setForm({ ...form, visibility: "public" })} />Public</label>
          <label className="flex items-center gap-2"><input type="radio" name="visibility" checked={form.visibility === "private"} onChange={() => setForm({ ...form, visibility: "private" })} />Private</label>
        </fieldset>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.readme} onChange={e => setForm({ ...form, readme: e.target.checked })} />Add a README file</label>
        <button type="submit" className={primary}>Create repository</button>
      </form>
    </main>
  );
}

type SearchData = { repos: Summary[]; code: { path: string; line: string }[]; scope: { owner: string; name: string } | null };

export function Highlight({ text, query }: { text: string; query: string }) {
  const q = query.trim();
  if (!q) return <>{text}</>;
  const parts: React.ReactNode[] = [];
  const lower = text.toLowerCase(), needle = q.toLowerCase();
  let i = 0, k = 0;
  for (let at = lower.indexOf(needle); at >= 0; at = lower.indexOf(needle, i)) {
    if (at > i) parts.push(text.slice(i, at));
    parts.push(<mark key={k++} className="bg-yellow-200">{text.slice(at, at + q.length)}</mark>);
    i = at + q.length;
  }
  parts.push(text.slice(i));
  return <>{parts}</>;
}

export function SearchPage() {
  const params = new URLSearchParams(window.location.search);
  const q = params.get("q") ?? "", repo = params.get("repo") ?? "";
  const type = params.get("type") ?? (repo ? "code" : "repositories");
  const [data, setData] = useState<SearchData | null>(null);
  useEffect(() => { get<SearchData>(`/api/search?q=${encodeURIComponent(q)}${repo ? `&repo=${encodeURIComponent(repo)}` : ""}`).then(r => setData(r.ok ? r.data : { repos: [], code: [], scope: null })); }, [q, repo]);
  const href = (t: string) => `/search?q=${encodeURIComponent(q)}${repo ? `&repo=${encodeURIComponent(repo)}` : ""}&type=${t}`;
  return (
    <main className="mx-auto flex max-w-5xl gap-6 p-8">
      <nav aria-label="Result types" className="w-48 space-y-1 text-sm">
        <Link href={href("repositories")} className="block rounded px-2 py-1 hover:bg-gray-100">Repositories</Link>
        {repo && <Link href={href("code")} className="block rounded px-2 py-1 hover:bg-gray-100">Code</Link>}
      </nav>
      <section className="flex-1">
        {repo && <p className="mb-2 text-sm text-gray-600">{`Searching in ${repo}`}</p>}
        {!data ? <p className="text-sm text-gray-500">Searching…</p> : type === "code" && repo ? (
          data.code.length === 0 ? <p className="text-sm">No code results</p> : (
            <ul className="space-y-3">
              {data.code.map(c => (
                <li key={c.path} className={`${card} p-3`}>
                  <Link href={`/${repo}/blob?path=${encodeURIComponent(c.path)}&q=${encodeURIComponent(q)}`} className="font-semibold text-blue-700 hover:underline">{c.path.split("/").pop()}</Link>
                  <span className="ml-2 text-xs text-gray-500">{c.path}</span>
                  {c.line && <pre className="mt-2 rounded bg-gray-50 p-2 text-xs"><Highlight text={c.line} query={q} /></pre>}
                </li>
              ))}
            </ul>
          )
        ) : data.repos.length === 0 ? <p className="text-sm">No results</p> : (
          <ul className="space-y-3">
            {data.repos.map(r => (
              <li key={r.fullName} className={`${card} p-3`}>
                <Link href={`/${r.owner}/${r.name}`} className="font-semibold text-blue-700 hover:underline">{r.name}</Link>
                <span className="ml-2 text-xs text-gray-500">{r.fullName}</span>
                <p className="text-sm text-gray-600">{r.description}</p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
