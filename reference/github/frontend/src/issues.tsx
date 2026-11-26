import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { get, patch, post, put } from "./http";
import { Link, navigate } from "./router";
import { ago, btn, card, Combo, danger, Field, input, linkClass, Message, primary, Select, useOutside } from "./ui";
import { DiffSummary, DiffView, repoPath, type FileDiff, type RepoInfo } from "./repo";

const query = () => new URLSearchParams(window.location.search);
type Item = { number: number; kind: string; title: string; state: string; author: string; createdAt: string; draft: boolean };

export function IssueList({ info, kind }: { info: RepoInfo; kind: "issue" | "pull" }) {
  const state = query().get("state") === "closed" ? "closed" : "open";
  const [items, setItems] = useState<Item[] | null>(null);
  const [signedIn, setSignedIn] = useState(false);
  const [filter, setFilter] = useState("");
  useEffect(() => { get(`/api/repos/${info.repo.owner}/${info.repo.name}/issues?kind=${kind}`).then(r => { if (r.ok) { setItems(r.data.items); setSignedIn(r.data.signedIn); } }); }, [info.repo.owner, info.repo.name, kind]);
  const base = `${repoPath(info.repo)}/${kind === "pull" ? "pulls" : "issues"}`;
  const all = items ?? [];
  const isClosed = (i: Item) => i.state !== "open";
  const shown = all.filter(i => (state === "closed" ? isClosed(i) : !isClosed(i)) && i.title.toLowerCase().includes(filter.trim().toLowerCase()));
  const noun = kind === "pull" ? "pull requests" : "issues";
  return (
    <section>
      <div className="mb-3 flex items-center gap-3">
        <input type="search" aria-label={kind === "pull" ? "Search pull requests" : "Search issues"} placeholder={`Filter ${noun}`} className={`${input} max-w-sm`} value={filter} onChange={e => setFilter(e.target.value)} />
        {signedIn && (kind === "pull"
          ? <Link href={`${repoPath(info.repo)}/compare`} className={primary}>New pull request</Link>
          : <Link href={`${repoPath(info.repo)}/issues/new`} className={primary}>New issue</Link>)}
      </div>
      <div className={card}>
        <div className="flex gap-4 border-b border-gray-200 bg-gray-50 px-4 py-2 text-sm">
          <span className={state === "open" ? "font-semibold" : ""}><Link href={base} className={linkClass}>Open</Link> {`(${all.filter(i => !isClosed(i)).length})`}</span>
          <span className={state === "closed" ? "font-semibold" : ""}><Link href={`${base}?state=closed`} className={linkClass}>Closed</Link> {`(${all.filter(isClosed).length})`}</span>
        </div>
        <ul className="divide-y divide-gray-100">
          {shown.map(i => (
            <li key={i.number} className="px-4 py-2 text-sm">
              <Link href={`${repoPath(info.repo)}/${kind === "pull" ? "pull" : "issues"}/${i.number}`} className="font-semibold text-gray-900 hover:text-blue-700">{i.title}</Link>
              <p className="text-xs text-gray-500">{`#${i.number} by ${i.author}${i.draft ? " · draft" : ""}`}</p>
            </li>
          ))}
          {items && shown.length === 0 && <li className="px-4 py-3 text-sm text-gray-500">{`No ${noun} match this filter.`}</li>}
        </ul>
      </div>
    </section>
  );
}

export function NewIssue({ info }: { info: RepoInfo }) {
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [error, setError] = useState("");
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await post<{ number: number }>(`/api/repos/${info.repo.owner}/${info.repo.name}/issues`, { title, body });
    if (!result.ok) { setError(result.error); return; }
    navigate(`${repoPath(info.repo)}/issues/${result.data.number}`);
  };
  return (
    <form onSubmit={submit} className="max-w-2xl space-y-3">
      <Message text={error} />
      <Field label="Title"><input className={input} value={title} onChange={e => setTitle(e.target.value)} /></Field>
      <Field label="Description"><textarea rows={6} className={input} value={body} onChange={e => setBody(e.target.value)} /></Field>
      <button type="submit" className={primary}>Submit new issue</button>
    </form>
  );
}

// ------------------------------------------------------------------ compare

type CompareData = { branches: string[]; base: string; head: string; commits: { sha: string; message: string; author: string; date: string }[]; files: FileDiff[]; identical: boolean; canWrite: boolean };

export function Compare({ info }: { info: RepoInfo }) {
  const params = query();
  const [base, setBase] = useState(params.get("base") ?? info.defaultBranch);
  const [head, setHead] = useState(params.get("head") ?? info.defaultBranch);
  const [data, setData] = useState<CompareData | null>(null);
  const [form, setForm] = useState<null | "pr" | "draft">(null);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [error, setError] = useState("");
  const api = `/api/repos/${info.repo.owner}/${info.repo.name}`;
  const run = useCallback((b: string, h: string) => get<CompareData>(`${api}/compare?base=${encodeURIComponent(b)}&head=${encodeURIComponent(h)}`).then(r => r.ok && setData(r.data)), [api]);
  useEffect(() => { void run(base, head); }, [run, base, head]);
  const create = async (event: FormEvent) => {
    event.preventDefault();
    const result = await post<{ number: number }>(`${api}/pulls`, { base, head, title, body, draft: form === "draft" });
    if (!result.ok) { setError(result.error); return; }
    navigate(`${repoPath(info.repo)}/pull/${result.data.number}`);
  };
  const options = info.branches.map(b => ({ value: b, label: b }));
  const label = form === "draft" ? "Create draft pull request" : "Create pull request";
  return (
    <section>
      <h2 className="mb-3 font-semibold">Comparing changes</h2>
      <div className={`${card} mb-4 flex flex-wrap items-center gap-3 p-3 text-sm`}>
        <span aria-hidden="true" className="pseudo-label" data-label="Base" />
        <Select label="Base" value={base} onChange={v => { setBase(v); setForm(null); }} options={options} />
        <span aria-hidden="true">←</span>
        <span aria-hidden="true" className="pseudo-label" data-label="Compare" />
        <Select label="Compare" value={head} onChange={v => { setHead(v); setForm(null); }} options={options} />
        <button type="button" className={btn} onClick={() => run(base, head)}>Compare changes</button>
      </div>
      {data && (data.identical ? <p className="mb-3 text-sm">These branches are identical.</p> : (
        <>
          <p className="mb-2 text-sm text-gray-700">{`${data.commits.length} ${data.commits.length === 1 ? "commit" : "commits"}`}</p>
          <ul className="mb-3 space-y-1 text-sm">{data.commits.map(c => <li key={c.sha}><span>{c.message}</span> <span className="text-xs text-gray-500">{c.author}</span></li>)}</ul>
        </>
      ))}
      {data?.canWrite && (form === null ? (
        <div className="mb-4 flex gap-2">
          <button type="button" className={primary} disabled={!data || data.identical} onClick={() => { setForm("pr"); setError(""); }}>Create pull request</button>
          <button type="button" className={btn} disabled={!data || data.identical} onClick={() => { setForm("draft"); setError(""); }}>Create draft pull request</button>
        </div>
      ) : (
        <form onSubmit={create} className={`${card} mb-4 max-w-2xl space-y-3 p-3`}>
          <Message text={error} />
          <Field label="Title"><input className={input} value={title} onChange={e => setTitle(e.target.value)} /></Field>
          <Field label="Description"><textarea rows={4} className={input} value={body} onChange={e => setBody(e.target.value)} /></Field>
          <div className="flex gap-2"><button type="submit" className={primary}>{label}</button><button type="button" className={btn} onClick={() => setForm(null)}>Cancel</button></div>
        </form>
      ))}
      {data && !data.identical && (<><DiffSummary files={data.files} /><DiffView files={data.files} /></>)}
    </section>
  );
}

// ------------------------------------------------------------------ issue and pull request view

type TimelineItem = { id: string; type: "comment" | "event" | "review"; author: string; body: string; at: string; state?: string };
type IssueData = {
  number: number; kind: string; title: string; body: string; state: string; author: string; createdAt: string;
  labels: string[]; milestone: string; assignees: string[]; timeline: TimelineItem[]; available: { labels: string[]; milestones: string[] };
  pull: null | {
    base: string; head: string; draft: boolean; reviewers: string[]; checks: { name: string; status: string; by: string }[];
    pending: { path: string; line: number; body: string }[]; commits: { sha: string; message: string; author: string; date: string }[];
    files: FileDiff[]; blocked: boolean; canMerge: boolean;
  };
  viewer: string | null; canTriage: boolean; canWrite: boolean; canAdmin: boolean; isAuthor: boolean;
};

/** Sidebar picker: the button is named by aria-label; its visible caption is CSS text so it adds no page text. */
function Picker({ label, values, options, onToggle, searchable }: { label: string; values: string[]; options: string[]; onToggle: (v: string) => void; searchable?: boolean }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [found, setFound] = useState<string[]>(options);
  const ref = useOutside(open, () => setOpen(false));
  useEffect(() => {
    if (!searchable) { setFound(options); return; }
    get(`/api/users?q=${encodeURIComponent(text)}`).then(r => r.ok && setFound(r.data.users));
  }, [text, searchable, options.join("\n")]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div ref={ref} className="relative">
      <button type="button" aria-label={label} className="pseudo-label w-full text-left text-xs font-semibold text-gray-600 hover:text-blue-700" data-label={`${label} ⚙`} onClick={() => setOpen(o => !o)} />
      {open && (
        <div className="absolute right-0 z-30 mt-1 w-56 rounded-md border border-gray-200 bg-white p-2 shadow-lg">
          {searchable && <input type="text" aria-label="Search" className={`${input} mb-2`} value={text} autoFocus onChange={e => setText(e.target.value)} />}
          <ul role="listbox" className="max-h-56 overflow-auto text-sm">
            {found.map(o => <li key={o} role="option" aria-selected={values.includes(o)} className="cursor-pointer rounded px-2 py-1 hover:bg-blue-50" onClick={() => { onToggle(o); setOpen(false); }}>{o}</li>)}
          </ul>
        </div>
      )}
    </div>
  );
}

function SideSection({ label, editable, children, picker }: { label: string; editable: boolean; children: ReactNode; picker: ReactNode }) {
  return (
    <div className="border-b border-gray-200 pb-3">
      {editable ? picker : <span aria-hidden="true" className="pseudo-label text-xs font-semibold text-gray-600" data-label={label} />}
      <div className="mt-1 flex flex-wrap gap-1 text-sm">{children}</div>
    </div>
  );
}

const REVIEW_TEXT: Record<string, string> = { approved: "Approved", changes_requested: "Changes requested", commented: "Reviewed" };

export function IssueView({ info, number, tab }: { info: RepoInfo; number: number; tab: string }) {
  const [data, setData] = useState<IssueData | null>(null);
  const [missing, setMissing] = useState(false);
  const [error, setError] = useState("");
  const [editingTitle, setEditingTitle] = useState<string | null>(null);
  const [editingBody, setEditingBody] = useState<string | null>(null);
  const [comment, setComment] = useState("");
  const [confirmMerge, setConfirmMerge] = useState(false);
  const [checkDraft, setCheckDraft] = useState<Record<string, string>>({});
  const [lineForm, setLineForm] = useState<{ path: string; line: number; body: string } | null>(null);
  const [review, setReview] = useState<{ body: string; state: string } | null>(null);
  const api = `/api/repos/${info.repo.owner}/${info.repo.name}/issues/${number}`;
  const load = useCallback(() => get<IssueData>(api).then(r => (r.ok ? setData(r.data) : setMissing(true))), [api]);
  useEffect(() => { void load(); }, [load]);
  if (missing) return <p>Not found.</p>;
  if (!data) return <p className="text-sm text-gray-500">Loading…</p>;
  const isPull = data.kind === "pull";
  const pull = data.pull;
  const noun = isPull ? "pull request" : "issue";
  const base = `${repoPath(info.repo)}/${isPull ? "pull" : "issues"}/${number}`;
  const change = async (body: Record<string, unknown>) => {
    const result = await patch(api, body);
    if (!result.ok) { setError(result.error); return false; }
    setError("");
    await load();
    return true;
  };
  const stateText = data.state === "merged" ? "Merged" : data.state === "closed" ? "Closed" : pull?.draft ? "Draft" : "Open";
  const badge = <span className={`rounded-full px-3 py-0.5 text-sm font-medium text-white ${stateText === "Open" ? "bg-green-600" : stateText === "Draft" ? "bg-gray-500" : stateText === "Merged" ? "bg-purple-600" : "bg-red-600"}`}>{stateText}</span>;
  const conversation = !isPull || tab === "conversation";

  const header = conversation ? (
    <div className="mb-4 border-b border-gray-200 pb-3">
      {editingTitle === null ? (
        <div className="flex items-start gap-3">
          <h2 className="text-2xl font-semibold">{data.title}</h2>
          {data.canTriage && <button type="button" className={btn} onClick={() => setEditingTitle(data.title)}>{isPull ? "Edit" : "Edit issue title"}</button>}
        </div>
      ) : (
        <form className="flex gap-2" onSubmit={async e => { e.preventDefault(); if (await change({ title: editingTitle })) setEditingTitle(null); }}>
          <input aria-label="Issue title" className={input} value={editingTitle} onChange={e => setEditingTitle(e.target.value)} />
          <button type="submit" className={primary}>Save issue title</button>
          <button type="button" className={btn} onClick={() => { setEditingTitle(null); setError(""); }}>Cancel</button>
        </form>
      )}
      <div className="mt-2 flex items-center gap-2 text-sm text-gray-600">
        {badge}
        {isPull && pull ? <span>{data.author} wants to merge into <code>{pull.base}</code> from <code>{pull.head}</code></span> : <span>{`#${data.number} opened by ${data.author} ${ago(data.createdAt)}`}</span>}
      </div>
    </div>
  ) : (
    <div className="mb-4 flex items-center gap-2 border-b border-gray-200 pb-3 text-sm">{badge}<span>{`Pull request #${data.number}`}</span></div>
  );

  const tabs = isPull && (
    <nav aria-label="Pull request" className="mb-4 flex gap-4 text-sm">
      <Link href={base} className={linkClass}>Conversation</Link>
      <Link href={`${base}/commits`} className={linkClass}>Commits</Link>
      <Link href={`${base}/files`} className={linkClass}>Files changed</Link>
    </nav>
  );

  if (isPull && pull && tab === "commits") {
    return (
      <section>{header}{tabs}
        <ul className={`${card} divide-y divide-gray-100 text-sm`}>
          {pull.commits.map(c => <li key={c.sha} className="px-4 py-2"><span className="font-medium">{c.message}</span><p className="text-xs text-gray-500">{`${c.author} · ${ago(c.date)}`}</p></li>)}
        </ul>
      </section>
    );
  }

  if (isPull && pull && tab === "files") {
    const signedIn = !!data.viewer;
    const submitReview = async (event: FormEvent) => {
      event.preventDefault();
      if (!review) return;
      const result = await post(`${api}/reviews`, review);
      if (!result.ok) { setError(result.error); return; }
      setReview(null);
      navigate(base);
    };
    return (
      <section>{header}{tabs}
        <Message text={error} />
        {signedIn && !data.isAuthor && (
          <div className="mb-3">
            {review === null ? <button type="button" className={primary} onClick={() => setReview({ body: "", state: "commented" })}>Review changes</button> : (
              <form onSubmit={submitReview} className={`${card} max-w-lg space-y-2 p-3 text-sm`}>
                <textarea aria-label="Summary" rows={3} className={input} value={review.body} onChange={e => setReview({ ...review, body: e.target.value })} />
                {[["commented", "General feedback"], ["approved", "Approve"], ["changes_requested", "Request changes"]].map(([value, text]) => (
                  <label key={value} className="flex items-center gap-2"><input type="radio" name="review-state" checked={review.state === value} onChange={() => setReview({ ...review, state: value })} />{text}</label>
                ))}
                <div className="flex gap-2"><button type="submit" className={primary}>Submit review</button><button type="button" className={btn} onClick={() => setReview(null)}>Cancel</button></div>
              </form>
            )}
          </div>
        )}
        {pull.pending.length > 0 && <p className="mb-2 text-sm text-gray-600">{`Your review in progress has ${pull.pending.length} ${pull.pending.length === 1 ? "comment" : "comments"}.`}</p>}
        <DiffSummary files={pull.files} />
        <DiffView files={pull.files}
          onComment={signedIn ? (path, line) => setLineForm({ path, line, body: "" }) : undefined}
          extra={(path, line) => {
            const notes = pull.pending.filter(p => p.path === path && p.line === line);
            const open = lineForm && lineForm.path === path && lineForm.line === line;
            if (!notes.length && !open) return null;
            return (
              <div className="space-y-2 bg-gray-50 p-2 font-sans">
                {notes.map((n, i) => <p key={i} className="rounded border border-yellow-300 bg-yellow-50 p-2 text-sm">{n.body}</p>)}
                {open && (
                  <form className="space-y-2" onSubmit={async e => {
                    e.preventDefault();
                    const result = await post(`${api}/pending`, lineForm);
                    if (!result.ok) { setError(result.error); return; }
                    setLineForm(null);
                    await load();
                  }}>
                    <textarea aria-label="Comment" rows={3} className={input} value={lineForm.body} onChange={e => setLineForm({ ...lineForm, body: e.target.value })} />
                    <div className="flex gap-2"><button type="submit" className={primary}>Start a review</button><button type="button" className={btn} onClick={() => setLineForm(null)}>Cancel</button></div>
                  </form>
                )}
              </div>
            );
          }} />
      </section>
    );
  }

  const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter(x => x !== v) : [...list, v]);
  return (
    <section>{header}{tabs}
      <Message text={error} />
      <div className="grid grid-cols-4 gap-6">
        <div className="col-span-3 space-y-3">
          <h3 className="text-sm font-semibold text-gray-600">Activity</h3>
          <div className={card}>
            <p className="border-b border-gray-100 bg-gray-50 px-3 py-1 text-xs text-gray-600"><strong>{data.author}</strong> {ago(data.createdAt)}</p>
            {editingBody === null ? (
              <div className="flex items-start justify-between gap-2 p-3">
                {data.body ? <p className="whitespace-pre-wrap text-sm">{data.body}</p> : <p className="text-sm italic text-gray-500">No description provided.</p>}
                {data.canTriage && <button type="button" className={btn} onClick={() => setEditingBody(data.body)}>{isPull ? "Edit description" : "Edit issue description"}</button>}
              </div>
            ) : (
              <form className="space-y-2 p-3" onSubmit={async e => { e.preventDefault(); if (await change({ body: editingBody })) setEditingBody(null); }}>
                <textarea aria-label="Issue description" rows={4} className={input} value={editingBody} onChange={e => setEditingBody(e.target.value)} />
                <div className="flex gap-2"><button type="submit" className={primary}>Save issue description</button><button type="button" className={btn} onClick={() => setEditingBody(null)}>Cancel</button></div>
              </form>
            )}
          </div>
          {data.timeline.map(item => item.type === "event" ? (
            <p key={item.id} className="pl-3 text-sm text-gray-600">{`${item.author} ${item.body} ${ago(item.at)}`}</p>
          ) : (
            <article key={item.id} className={card}>
              <p className="border-b border-gray-100 bg-gray-50 px-3 py-1 text-xs text-gray-600"><strong>{item.author}</strong>{item.type === "review" && <span className="ml-2 font-semibold">{REVIEW_TEXT[item.state ?? "commented"]}</span>}</p>
              {item.body && <div className="space-y-1 p-3 text-sm">{item.body.split("\n").map((line, i) => <p key={i}>{line}</p>)}</div>}
            </article>
          ))}
          {isPull && pull && data.state === "open" && pull.checks.length > 0 && (
            <section aria-label="Checks" className={`${card} space-y-2 p-3 text-sm`}>
              {pull.checks.map(c => (
                <div key={c.name} className="flex flex-wrap items-center gap-3">
                  <p className="font-medium">{`${c.name}: ${c.status}`}</p>
                  <p className="text-xs text-gray-500">{`Set by ${c.by}`}</p>
                  {data.canWrite && (
                    <>
                      <Combo label={`${c.name} status`} value={checkDraft[c.name] ?? c.status} onChange={v => setCheckDraft({ ...checkDraft, [c.name]: v })}
                        options={["Pending", "Success", "Failure"].map(s => ({ value: s, label: s }))} />
                      <button type="button" className={btn} onClick={async () => { await put(`${api}/checks`, { name: c.name, status: checkDraft[c.name] ?? c.status }); setCheckDraft({}); await load(); }}>Save status</button>
                    </>
                  )}
                </div>
              ))}
            </section>
          )}
          {isPull && pull && data.state === "open" && (
            <section aria-label="Merge" className={`${card} space-y-2 p-3 text-sm`}>
              <p>{pull.draft ? "This pull request is still a work in progress." : pull.blocked ? "Merging is blocked by branch protection rules." : "This branch has no conflicts with the base branch."}</p>
              <div className="flex gap-2">
                {!confirmMerge ? <button type="button" className={primary} disabled={!pull.canMerge} onClick={() => setConfirmMerge(true)}>Merge pull request</button> : (
                  <>
                    <button type="button" className={primary} onClick={async () => { const r = await post(`${api}/merge`, {}); setConfirmMerge(false); if (!r.ok) setError(r.error); await load(); }}>Confirm merge</button>
                    <button type="button" className={btn} onClick={() => setConfirmMerge(false)}>Cancel</button>
                  </>
                )}
                {pull.draft && (data.isAuthor || data.canWrite) && <button type="button" className={btn} onClick={() => change({ draft: false })}>Ready for review</button>}
              </div>
            </section>
          )}
          {data.state === "merged" && <p className={`${card} p-3 text-sm`}>This pull request is complete.</p>}
          {data.viewer ? (
            <form className="space-y-2" onSubmit={async e => {
              e.preventDefault();
              const result = await post(`${api}/comments`, { body: comment });
              if (!result.ok) { setError(result.error); return; }
              setComment("");
              await load();
            }}>
              <textarea aria-label="Comment" rows={3} className={input} placeholder="Leave a comment" value={comment} onChange={e => setComment(e.target.value)} />
              <div className="flex gap-2">
                {(data.isAuthor || data.canTriage || (isPull && data.canWrite)) && data.state !== "merged" && (
                  data.state === "open"
                    ? <button type="button" className={danger} onClick={() => change({ state: "closed" })}>{`Close ${noun}`}</button>
                    : <button type="button" className={btn} onClick={() => change({ state: "open" })}>{`Reopen ${noun}`}</button>
                )}
                <button type="submit" className={primary} disabled={!comment.trim()}>Comment</button>
              </div>
            </form>
          ) : <p className="text-sm text-gray-500">Sign in to join the discussion.</p>}
        </div>
        <aside className="space-y-3">
          {isPull && pull && (
            <SideSection label="Reviewers" editable={data.isAuthor || data.canWrite}
              picker={<Picker label="Reviewers" values={pull.reviewers} options={[]} searchable onToggle={v => change({ reviewers: toggle(pull.reviewers, v) })} />}>
              {pull.reviewers.map(r => (
                <span key={r} className="flex items-center gap-1 rounded-full border px-2"><span>{r}</span>
                  {(data.isAuthor || data.canWrite) && <button type="button" aria-label={`Remove ${r}`} className="text-xs text-gray-500" onClick={() => change({ reviewers: pull.reviewers.filter(x => x !== r) })}>✕</button>}
                </span>
              ))}
            </SideSection>
          )}
          <SideSection label="Assignees" editable={data.canTriage}
            picker={<Picker label="Assignees" values={data.assignees} options={[]} searchable onToggle={v => change({ assignees: toggle(data.assignees, v) })} />}>
            {data.assignees.map(a => <span key={a} className="rounded-full border px-2">{a}</span>)}
          </SideSection>
          <SideSection label="Labels" editable={data.canTriage}
            picker={<Picker label="Labels" values={data.labels} options={data.available.labels} onToggle={v => change({ labels: toggle(data.labels, v) })} />}>
            {data.labels.map(l => <span key={l} className="rounded-full bg-blue-100 px-2 text-blue-800">{l}</span>)}
          </SideSection>
          <SideSection label="Milestone" editable={data.canTriage}
            picker={<Picker label="Milestone" values={data.milestone ? [data.milestone] : []} options={data.available.milestones} onToggle={v => change({ milestone: data.milestone === v ? "" : v })} />}>
            {data.milestone && <span className="rounded-full border px-2">{data.milestone}</span>}
          </SideSection>
        </aside>
      </div>
    </section>
  );
}
