import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { get, post, put } from "./http";
import { Link, navigate } from "./router";
import { btn, card, danger, Dialog, Field, input, linkClass, Message, primary, Select, ago, useOutside } from "./ui";
import { Highlight } from "./home";
import { Compare, IssueList, IssueView, NewIssue } from "./issues";

export type Summary = { owner: string; name: string; fullName: string; description: string; visibility: string; updatedAt: string; forkOf: string | null };
export type RepoInfo = {
  repo: Summary; level: number; defaultBranch: string; branch: string; branches: string[]; files: Record<string, string>; commitCount: number;
  protections: { pattern: string; approvals: number; checks: string[] }[]; canAdmin: boolean; canWrite: boolean; signedIn: boolean;
};
export type DiffLine = { type: "add" | "del" | "ctx"; text: string; oldNo: number | null; newNo: number | null };
export type FileDiff = { path: string; additions: number; deletions: number; lines: DiffLine[] };

const query = () => new URLSearchParams(window.location.search);
export const repoPath = (r: { owner: string; name: string }) => `/${r.owner}/${r.name}`;
const ownerHref = (owner: string) => `/orgs/${owner}`;

export function useRepo(owner: string, repo: string, branch = "", page = "") {
  const [info, setInfo] = useState<RepoInfo | null>(null);
  const [missing, setMissing] = useState(false);
  const load = useCallback(() => get<RepoInfo>(`/api/repos/${owner}/${repo}${branch ? `?branch=${encodeURIComponent(branch)}` : ""}`).then(r => (r.ok ? setInfo(r.data) : setMissing(true))), [owner, repo, branch]);
  // Refreshed on every repository page change; the previous data keeps rendering meanwhile.
  useEffect(() => { void load(); }, [load, page]);
  return { info, missing, reload: load };
}

export function RepoShell({ owner, name, info, children }: { owner: string; name: string; info: RepoInfo | null; children: ReactNode }) {
  const base = info ? repoPath(info.repo) : `/${owner}/${name}`;
  return (
    <main className="mx-auto max-w-6xl p-6">
      <div className="flex items-center gap-3">
        <h1 className="text-xl"><Link href={ownerHref(info?.repo.owner ?? owner)} className={linkClass}>{info?.repo.owner ?? owner}</Link> / <Link href={base} className={`${linkClass} font-semibold`}>{info?.repo.name ?? name}</Link></h1>
        {info && <span className="rounded-full border border-gray-300 px-2 text-xs text-gray-600">{info.repo.visibility === "private" ? "Private" : "Public"}</span>}
      </div>
      {info?.repo.forkOf && <p className="text-xs text-gray-600">Forked from <Link href={`/${info.repo.forkOf}`} className={linkClass}>{info.repo.forkOf}</Link></p>}
      <nav aria-label="Repository" className="my-4 flex gap-5 border-b border-gray-200 pb-2 text-sm">
        <Link href={base} className={linkClass}>Code</Link>
        <Link href={`${base}/issues`} className={linkClass}>Issues</Link>
        <Link href={`${base}/pulls`} className={linkClass}>Pull requests</Link>
        <Link href={`${base}/settings`} className={linkClass}>Settings</Link>
      </nav>
      {children}
    </main>
  );
}

export function RepoRoutes({ owner, repo, rest }: { owner: string; repo: string; rest: string[] }) {
  const [a, b, c] = rest;
  const branch = query().get("branch") ?? "";
  const page = `${rest.join("/")}${window.location.search}`;
  const { info, missing, reload } = useRepo(owner, repo, branch, page);
  if (missing) return <main className="p-8"><p>Repository not found.</p></main>;
  if (!info) return <RepoShell owner={owner} name={repo} info={null}><p className="text-sm text-gray-500">Loading…</p></RepoShell>;
  let body: ReactNode;
  if (!a) body = <CodeView info={info} reload={reload} />;
  else if (a === "blob") body = <BlobView info={info} />;
  else if (a === "commits") body = <Commits info={info} />;
  else if (a === "commit" && b) body = <CommitView info={info} sha={b} />;
  else if (a === "new") body = <NewFile info={info} />;
  else if (a === "fork") body = <ForkForm info={info} />;
  else if (a === "settings") body = <Settings info={info} tab={b ?? "general"} reload={reload} />;
  else if (a === "compare") body = <Compare info={info} />;
  else if (a === "issues" && b === "new") body = <NewIssue info={info} />;
  else if (a === "issues" && b) body = <IssueView info={info} number={Number(b)} tab="conversation" />;
  else if (a === "issues") body = <IssueList info={info} kind="issue" />;
  else if (a === "pulls") body = <IssueList info={info} kind="pull" />;
  else if (a === "pull" && b) body = <IssueView info={info} number={Number(b)} tab={c ?? "conversation"} />;
  else body = <p>Page not found.</p>;
  return <RepoShell owner={owner} name={repo} info={info}><div key={page}>{body}</div></RepoShell>;
}

// ------------------------------------------------------------------ code browsing

function BranchSelector({ info, onCreated }: { info: RepoInfo; onCreated: () => void }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const ref = useOutside(open, () => setOpen(false));
  const go = (name: string) => { setOpen(false); navigate(`${repoPath(info.repo)}?branch=${encodeURIComponent(name)}`); };
  const q = text.trim();
  const matches = info.branches.filter(b => b.toLowerCase().includes(q.toLowerCase()));
  const valid = /^[A-Za-z0-9._/-]+$/.test(q) && !q.includes("..") && !q.startsWith("/") && !q.endsWith("/") && !q.startsWith("-") && !q.endsWith(".lock") && !q.endsWith(".");
  const create = async () => {
    const result = await post(`/api/repos/${info.repo.owner}/${info.repo.name}/branches`, { name: q, from: info.branch });
    if (!result.ok) { setError(result.error); return; }
    onCreated();
    go(q);
  };
  return (
    <div ref={ref} className="relative">
      <button type="button" className={btn} onClick={() => { setOpen(o => !o); setText(""); setError(""); }}>Branch <strong>{info.branch}</strong></button>
      {open && (
        <div className="absolute z-30 mt-1 w-72 rounded-md border border-gray-200 bg-white p-2 shadow-lg">
          <input type="text" aria-label="Find a branch" placeholder="Find or create a branch…" autoFocus className={input} value={text}
            onChange={e => { setText(e.target.value); setError(""); }} onKeyDown={e => { if (e.key === "Escape") { e.preventDefault(); setOpen(false); } }} />
          <ul role="listbox" aria-label="Branches" className="mt-2 max-h-60 overflow-auto text-sm">
            {matches.map(b => <li key={b} role="option" aria-selected={b === info.branch} className="cursor-pointer rounded px-2 py-1 hover:bg-blue-50" onClick={() => go(b)}>{b}</li>)}
            {q && !info.branches.includes(q) && info.canWrite && valid && (
              <li role="option" aria-selected={false} className="cursor-pointer rounded px-2 py-1 hover:bg-blue-50" onClick={create}>{`Create branch ${q} from ${info.branch}`}</li>
            )}
          </ul>
          {matches.length === 0 && (q && !valid ? <p className="px-2 py-1 text-sm text-red-700">Invalid branch name</p> : <p className="px-2 py-1 text-sm text-gray-500">No matching branch</p>)}
          {error && <p className="px-2 py-1 text-sm text-red-700">{error}</p>}
        </div>
      )}
    </div>
  );
}

function CloneMenu({ info }: { info: RepoInfo }) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"https" | "ssh">("https");
  const [copied, setCopied] = useState(false);
  const ref = useOutside(open, () => setOpen(false));
  const url = tab === "https" ? `${window.location.origin}/${info.repo.fullName}.git` : `git@${window.location.hostname}:${info.repo.fullName}.git`;
  const copy = async () => { try { await navigator.clipboard.writeText(url); } catch { /* copying is best effort */ } setCopied(true); };
  return (
    <div ref={ref} className="relative">
      <button type="button" className={primary} onClick={() => { setOpen(o => !o); setCopied(false); }}>Code</button>
      {open && (
        <div className="absolute right-0 z-30 mt-1 w-96 rounded-md border border-gray-200 bg-white p-3 shadow-lg">
          <div role="tablist" aria-label="Clone protocol" className="mb-2 flex gap-2 text-sm">
            <button type="button" role="tab" aria-selected={tab === "https"} className={tab === "https" ? "font-semibold underline" : ""} onClick={() => { setTab("https"); setCopied(false); }}>HTTPS</button>
            <button type="button" role="tab" aria-selected={tab === "ssh"} className={tab === "ssh" ? "font-semibold underline" : ""} onClick={() => { setTab("ssh"); setCopied(false); }}>SSH</button>
          </div>
          <div className="flex gap-2">
            <input readOnly aria-label="Clone URL" className={input} value={url} />
            <button type="button" className={btn} onClick={copy}>Copy clone URL</button>
          </div>
          {copied && <p role="status" className="mt-2 text-xs text-green-700">Copied</p>}
        </div>
      )}
    </div>
  );
}

function AddFileMenu({ info }: { info: RepoInfo }) {
  const [open, setOpen] = useState(false);
  const ref = useOutside(open, () => setOpen(false));
  return (
    <div ref={ref} className="relative">
      <button type="button" className={btn} onClick={() => setOpen(o => !o)}>Add file</button>
      {open && (
        <div role="menu" className="absolute right-0 z-30 mt-1 w-48 rounded-md border border-gray-200 bg-white py-1 shadow">
          <button type="button" role="menuitem" className="block w-full px-3 py-1.5 text-left text-sm hover:bg-gray-100" onClick={() => navigate(`${repoPath(info.repo)}/new?branch=${encodeURIComponent(info.branch)}`)}>Create new file</button>
        </div>
      )}
    </div>
  );
}

function entries(files: Record<string, string>, dir: string) {
  const prefix = dir ? `${dir}/` : "";
  const dirs = new Set<string>(), list: string[] = [];
  for (const path of Object.keys(files)) {
    if (!path.startsWith(prefix)) continue;
    const rest = path.slice(prefix.length);
    if (rest.includes("/")) dirs.add(rest.split("/")[0]);
    else list.push(rest);
  }
  return { dirs: [...dirs].sort(), files: list.sort() };
}

function Breadcrumb({ info, path }: { info: RepoInfo; path: string }) {
  const parts = path.split("/").filter(Boolean);
  const branch = `branch=${encodeURIComponent(info.branch)}`;
  return (
    <p className="mb-2 text-sm">
      <Link href={`${repoPath(info.repo)}?${branch}`} className={linkClass}>{info.repo.name}</Link>
      {parts.map((part, i) => {
        const sub = parts.slice(0, i + 1).join("/");
        const isFile = i === parts.length - 1 && info.files[sub] !== undefined;
        return <span key={sub}> / <Link href={isFile ? `${repoPath(info.repo)}/blob?${branch}&path=${encodeURIComponent(sub)}` : `${repoPath(info.repo)}?${branch}&path=${encodeURIComponent(sub)}`} className={linkClass}>{part}</Link></span>;
      })}
    </p>
  );
}

function CodeView({ info, reload }: { info: RepoInfo; reload: () => void }) {
  const dir = query().get("path") ?? "";
  const { dirs, files } = entries(info.files, dir);
  const base = repoPath(info.repo);
  const branch = `branch=${encodeURIComponent(info.branch)}`;
  const readme = files.find(f => /^readme(\.md)?$/i.test(f));
  return (
    <section>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <BranchSelector info={info} onCreated={reload} />
        <span className="text-sm text-gray-600"><Link href={`${base}/commits?${branch}`} className={linkClass}>Commits</Link> <span>{`(${info.commitCount})`}</span></span>
        <div className="ml-auto flex gap-2">
          {info.signedIn && <button type="button" className={btn} onClick={() => navigate(`${base}/fork`)}>Fork</button>}
          {info.canWrite && <AddFileMenu info={info} />}
          <CloneMenu info={info} />
        </div>
      </div>
      {info.repo.description && <p className="mb-3 text-sm text-gray-700">{info.repo.description}</p>}
      {dir && <Breadcrumb info={info} path={dir} />}
      {dirs.length + files.length === 0 ? <p className={`${card} p-4 text-sm`}>This repository is empty.</p> : (
        <ul className={`${card} divide-y divide-gray-100 text-sm`}>
          {dirs.map(d => <li key={d} className="px-4 py-2"><span aria-hidden="true" className="mr-2">📁</span><Link href={`${base}?${branch}&path=${encodeURIComponent(dir ? `${dir}/${d}` : d)}`} className={linkClass}>{d}</Link></li>)}
          {files.map(f => <li key={f} className="px-4 py-2"><span aria-hidden="true" className="mr-2">📄</span><Link href={`${base}/blob?${branch}&path=${encodeURIComponent(dir ? `${dir}/${f}` : f)}`} className={linkClass}>{f}</Link></li>)}
        </ul>
      )}
      {readme && (
        <article className={`${card} mt-4 p-4`}>
          <h2 className="mb-2 text-sm font-semibold">{readme}</h2>
          <pre className="whitespace-pre-wrap text-sm">{info.files[dir ? `${dir}/${readme}` : readme]}</pre>
        </article>
      )}
    </section>
  );
}

function BlobView({ info }: { info: RepoInfo }) {
  const params = query();
  const path = params.get("path") ?? "";
  const q = params.get("q") ?? "";
  const content = info.files[path];
  if (content === undefined) return <p>File not found.</p>;
  const lines = content.replace(/\n$/, "").split("\n");
  return (
    <section>
      <Breadcrumb info={info} path={path} />
      <p className="mb-2 text-xs text-gray-500">{`${lines.length} lines · on ${info.branch}`}</p>
      <div className={`${card} overflow-auto font-mono text-sm`}>
        {lines.map((line, i) => (
          <div key={i} className="flex">
            <span aria-hidden="true" className="w-12 select-none pr-3 text-right text-gray-400">{i + 1}</span>
            <span className="whitespace-pre">{q ? <Highlight text={line} query={q} /> : line}</span>
          </div>
        ))}
      </div>
    </section>
  );
}

type CommitSummary = { sha: string; message: string; author: string; date: string };

function Commits({ info }: { info: RepoInfo }) {
  const [commits, setCommits] = useState<CommitSummary[] | null>(null);
  useEffect(() => { get(`/api/repos/${info.repo.owner}/${info.repo.name}/commits?branch=${encodeURIComponent(info.branch)}`).then(r => setCommits(r.ok ? r.data.commits : [])); }, [info.repo.owner, info.repo.name, info.branch]);
  return (
    <section>
      <h2 className="mb-3 font-semibold">{`History of ${info.branch}`}</h2>
      <ul className={`${card} divide-y divide-gray-100 text-sm`}>
        {(commits ?? []).map(c => (
          <li key={c.sha} className="px-4 py-2">
            <Link href={`${repoPath(info.repo)}/commit/${c.sha}`} className="font-medium text-blue-700 hover:underline">{c.message}</Link>
            <p className="text-xs text-gray-500"><span>{c.author}</span> · <span>{ago(c.date)}</span> · <code>{c.sha.slice(0, 7)}</code></p>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function DiffSummary({ files }: { files: FileDiff[] }) {
  const add = files.reduce((s, f) => s + f.additions, 0), del = files.reduce((s, f) => s + f.deletions, 0);
  return <p className="mb-3 text-sm text-gray-700">{`Changed files: ${files.length} · ${add} ${add === 1 ? "addition" : "additions"} and ${del} ${del === 1 ? "deletion" : "deletions"}`}</p>;
}

export function DiffView({ files, onComment, extra }: { files: FileDiff[]; onComment?: (path: string, line: number) => void; extra?: (path: string, line: number) => ReactNode }) {
  return (
    <div className="space-y-4">
      {files.map(f => (
        <section key={f.path} className={card}>
          <h3 className="border-b border-gray-200 bg-gray-50 px-3 py-2 font-mono text-sm">{f.path}</h3>
          <table className="w-full font-mono text-xs">
            <tbody>
              {f.lines.map((l, i) => {
                const line = l.newNo ?? l.oldNo ?? 0;
                return [
                  <tr key={i} className={l.type === "add" ? "bg-green-50" : l.type === "del" ? "bg-red-50" : ""}>
                    <td aria-hidden="true" className="w-10 select-none px-2 text-right text-gray-400">{l.oldNo ?? ""}</td>
                    <td aria-hidden="true" className="w-10 select-none px-2 text-right text-gray-400">{l.newNo ?? ""}</td>
                    <td className="w-6">{onComment && l.type !== "del" && (
                      <button type="button" className="rounded bg-blue-600 px-1 text-white" onClick={() => onComment(f.path, line)}><span className="sr-only">{`Add comment on line ${line}`}</span><span aria-hidden="true">＋</span></button>
                    )}</td>
                    <td className="whitespace-pre px-2">{`${l.type === "add" ? "+" : l.type === "del" ? "−" : " "} ${l.text}`}</td>
                  </tr>,
                  extra && l.type !== "del" ? <tr key={`${i}-x`}><td colSpan={4}>{extra(f.path, line)}</td></tr> : null,
                ];
              })}
            </tbody>
          </table>
        </section>
      ))}
    </div>
  );
}

function CommitView({ info, sha }: { info: RepoInfo; sha: string }) {
  const [data, setData] = useState<{ commit: CommitSummary; files: FileDiff[] } | null>(null);
  useEffect(() => { get(`/api/repos/${info.repo.owner}/${info.repo.name}/commit/${sha}`).then(r => r.ok && setData(r.data)); }, [info.repo.owner, info.repo.name, sha]);
  if (!data) return <p className="text-sm text-gray-500">Loading…</p>;
  return (
    <section>
      <h2 className="text-lg font-semibold">{data.commit.message}</h2>
      <p className="mb-3 text-xs text-gray-500"><span>{data.commit.author}</span> · <span>{ago(data.commit.date)}</span> · <code>{data.commit.sha.slice(0, 7)}</code></p>
      <DiffSummary files={data.files} />
      <DiffView files={data.files} />
    </section>
  );
}

function NewFile({ info }: { info: RepoInfo }) {
  const [form, setForm] = useState({ path: "", content: "", message: "" });
  const [error, setError] = useState("");
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await post(`/api/repos/${info.repo.owner}/${info.repo.name}/files`, { ...form, branch: info.branch });
    if (!result.ok) { setError(result.error); return; }
    navigate(`${repoPath(info.repo)}/blob?branch=${encodeURIComponent(info.branch)}&path=${encodeURIComponent(form.path.trim())}`);
  };
  return (
    <form onSubmit={submit} className="max-w-2xl space-y-3">
      <Message text={error} />
      <Field label="File name"><input className={input} value={form.path} onChange={e => setForm({ ...form, path: e.target.value })} /></Field>
      <textarea aria-label="File contents" rows={10} className={`${input} font-mono`} value={form.content} onChange={e => setForm({ ...form, content: e.target.value })} />
      <Field label="Commit message"><input className={input} value={form.message} onChange={e => setForm({ ...form, message: e.target.value })} /></Field>
      <button type="submit" className={primary}>Commit changes</button>
    </form>
  );
}

function ForkForm({ info }: { info: RepoInfo }) {
  const [name, setName] = useState(info.repo.name);
  const [error, setError] = useState("");
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await post<{ owner: string; name: string }>(`/api/repos/${info.repo.owner}/${info.repo.name}/forks`, { name, visibility: info.repo.visibility });
    if (!result.ok) { setError(result.error); return; }
    navigate(`/${result.data.owner}/${result.data.name}`);
  };
  return (
    <form onSubmit={submit} className="max-w-lg space-y-3">
      <h2 className="font-semibold">Create a new fork</h2>
      <Message text={error} />
      <Field label="Repository name"><input className={input} value={name} onChange={e => setName(e.target.value)} /></Field>
      <button type="submit" className={primary}>Create fork</button>
    </form>
  );
}

// ------------------------------------------------------------------ settings

function Settings({ info, tab, reload }: { info: RepoInfo; tab: string; reload: () => void }) {
  const base = `${repoPath(info.repo)}/settings`;
  if (!info.canAdmin) return <p className="text-sm">Access denied</p>;
  return (
    <div className="flex gap-6">
      <nav aria-label="Settings" className="w-48 space-y-1 text-sm">
        <Link href={base} className="block rounded px-2 py-1 hover:bg-gray-100">General</Link>
        <Link href={`${base}/access`} className="block rounded px-2 py-1 hover:bg-gray-100">Manage access</Link>
        <Link href={`${base}/branches`} className="block rounded px-2 py-1 hover:bg-gray-100">Branches</Link>
      </nav>
      <section className="flex-1">
        {tab === "access" ? <AccessSettings info={info} /> : tab === "branches" ? <BranchSettings info={info} reload={reload} /> : <GeneralSettings info={info} reload={reload} />}
      </section>
    </div>
  );
}

function GeneralSettings({ info, reload }: { info: RepoInfo; reload: () => void }) {
  const [confirm, setConfirm] = useState(false);
  const target = info.repo.visibility === "private" ? "public" : "private";
  return (
    <div className="space-y-3">
      <h2 className="font-semibold">General</h2>
      <p className="text-sm">{`This repository is currently ${info.repo.visibility}.`}</p>
      <button type="button" className={danger} onClick={() => setConfirm(true)}>Change visibility</button>
      {confirm && (
        <Dialog title="Change repository visibility">
          <p className="mb-3 text-sm">{`Make ${info.repo.fullName} ${target}?`}</p>
          <div className="flex gap-2">
            <button type="button" className={danger} onClick={async () => { await put(`/api/repos/${info.repo.owner}/${info.repo.name}/visibility`, { visibility: target }); setConfirm(false); reload(); }}>{`Make ${target}`}</button>
            <button type="button" className={btn} onClick={() => setConfirm(false)}>Cancel</button>
          </div>
        </Dialog>
      )}
    </div>
  );
}

const ROLE_OPTIONS = ["read", "triage", "write", "maintain", "admin"].map(r => ({ value: r, label: r[0].toUpperCase() + r.slice(1) }));

function AccessSettings({ info }: { info: RepoInfo }) {
  const [grants, setGrants] = useState<{ type: string; subject: string; role: string }[]>([]);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ type: "user", subject: "", role: "read" });
  const [message, setMessage] = useState({ text: "", ok: false });
  const url = `/api/repos/${info.repo.owner}/${info.repo.name}/access`;
  const load = useCallback(() => get(url).then(r => { if (r.ok) { setGrants(r.data.grants); setDrafts({}); } }), [url]);
  useEffect(() => { void load(); }, [load]);
  const save = async (grant: { type: string; subject: string; role: string }) => {
    const result = await put(url, grant);
    setMessage(result.ok ? { text: `Access for ${grant.subject} saved`, ok: true } : { text: result.error, ok: false });
    await load();
  };
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between"><h2 className="font-semibold">Manage access</h2>
        <button type="button" className={primary} onClick={() => setAdding(a => !a)}>Add people or teams</button></div>
      {adding && (
        <form onSubmit={async e => { e.preventDefault(); await save(form); setForm({ ...form, subject: "" }); }} className={`${card} flex items-end gap-2 p-3`}>
          <Select label="Grant type" value={form.type} onChange={v => setForm({ ...form, type: v })} options={[{ value: "user", label: "Person" }, { value: "team", label: "Team" }]} />
          <input aria-label="Username or team" className={input} value={form.subject} onChange={e => setForm({ ...form, subject: e.target.value })} />
          <Select label="New grant role" value={form.role} onChange={v => setForm({ ...form, role: v })} options={ROLE_OPTIONS} />
          <button type="submit" className={primary}>Add</button>
        </form>
      )}
      <Message text={message.text} tone={message.ok ? "ok" : "error"} />
      <table className={`${card} w-full text-sm`}>
        <thead><tr><th className="px-3 py-2 text-left">Name</th><th className="px-3 py-2 text-left">Current role</th><th className="px-3 py-2 text-left">Change</th></tr></thead>
        <tbody>
          {grants.map(g => {
            const k = `${g.type}:${g.subject}`;
            return (
              <tr key={k} aria-label={g.subject} className="border-t border-gray-100">
                <td className="px-3 py-2">{g.subject} <span className="text-xs text-gray-500">{g.type === "team" ? "team" : "person"}</span></td>
                <td className="px-3 py-2">{ROLE_OPTIONS.find(r => r.value === g.role)?.label}</td>
                <td className="flex gap-2 px-3 py-2">
                  <Select label="Role" value={drafts[k] ?? g.role} onChange={v => setDrafts({ ...drafts, [k]: v })} options={ROLE_OPTIONS} />
                  <button type="button" className={btn} onClick={() => save({ ...g, role: drafts[k] ?? g.role })}>Save</button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function BranchSettings({ info, reload }: { info: RepoInfo; reload: () => void }) {
  const [branch, setBranch] = useState(info.defaultBranch);
  const [confirm, setConfirm] = useState(false);
  const [adding, setAdding] = useState(false);
  const [rule, setRule] = useState({ pattern: "", review: false, check: false });
  const [message, setMessage] = useState({ text: "", ok: false });
  const base = `/api/repos/${info.repo.owner}/${info.repo.name}`;
  const createRule = async (event: FormEvent) => {
    event.preventDefault();
    const result = await post(`${base}/protections`, { pattern: rule.pattern, approvals: rule.review ? 1 : 0, checks: rule.check ? ["test"] : [] });
    if (!result.ok) { setMessage({ text: result.error, ok: false }); return; }
    setAdding(false);
    setRule({ pattern: "", review: false, check: false });
    setMessage({ text: "Branch protection rule saved", ok: true });
    reload();
  };
  return (
    <div className="space-y-6">
      <section className="space-y-2">
        <h2 className="font-semibold">Default branch</h2>
        <div className="flex gap-2">
          <Select label="Default branch" value={branch} onChange={setBranch} options={info.branches.map(b => ({ value: b, label: b }))} />
          <button type="button" className={btn} onClick={() => setConfirm(true)}>Update default branch</button>
        </div>
      </section>
      <Message text={message.text} tone={message.ok ? "ok" : "error"} />
      <section className="space-y-2">
        <div className="flex items-center justify-between"><h2 className="font-semibold">Branch protection rules</h2>
          {!adding && <button type="button" className={btn} onClick={() => setAdding(true)}>Add branch protection rule</button>}</div>
        {adding && (
          <form onSubmit={createRule} className={`${card} space-y-2 p-3 text-sm`}>
            <Field label="Branch name pattern"><input className={input} value={rule.pattern} onChange={e => setRule({ ...rule, pattern: e.target.value })} /></Field>
            <label className="flex items-center gap-2"><input type="checkbox" checked={rule.review} onChange={e => setRule({ ...rule, review: e.target.checked })} />Require 1 approval before merging</label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={rule.check} onChange={e => setRule({ ...rule, check: e.target.checked })} />Require status check: test</label>
            <div className="flex gap-2"><button type="submit" className={primary}>Create</button><button type="button" className={btn} onClick={() => setAdding(false)}>Cancel</button></div>
          </form>
        )}
        <ul className="space-y-2">
          {info.protections.map(p => (
            <li key={p.pattern} className={`${card} p-3 text-sm`}>
              <p className="font-mono font-semibold">{p.pattern}</p>
              {p.approvals > 0 && <p>{`Requires ${p.approvals} ${p.approvals === 1 ? "approval" : "approvals"}`}</p>}
              {p.checks.map(c => <p key={c}>{`Required status check: ${c}`}</p>)}
            </li>
          ))}
        </ul>
      </section>
      {confirm && (
        <Dialog title="Change default branch">
          <p className="mb-3 text-sm">{`New pull requests and clones will use ${branch}.`}</p>
          <div className="flex gap-2">
            <button type="button" className={danger} onClick={async () => {
              const result = await put(`${base}/default-branch`, { branch });
              setConfirm(false);
              setMessage(result.ok ? { text: "Default branch changed", ok: true } : { text: result.error, ok: false });
              reload();
            }}>Confirm</button>
            <button type="button" className={btn} onClick={() => setConfirm(false)}>Cancel</button>
          </div>
        </Dialog>
      )}
    </div>
  );
}
