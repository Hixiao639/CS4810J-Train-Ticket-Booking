import type { UiPageProps } from "./ui-runtime";
import { capitalize, Feed, Layout, link, list, primary, SummaryRow, tagLink, text, type Summary } from "./layout";

export function HomePage({ data }: UiPageProps) {
  return <Layout data={data} page="home" current="home" sidebar><Feed data={data} heading="Top Questions" /></Layout>;
}

export function QuestionsPage({ data }: UiPageProps) {
  return <Layout data={data} page="questions" current="questions" sidebar><Feed data={data} heading="All Questions" filter /></Layout>;
}

export function SearchPage({ data }: UiPageProps) {
  const results = list<Summary>(data["search.results"]);
  return (
    <Layout data={data} page="search" current="questions" sidebar>
      <h1 className="text-2xl">Search Results</h1>
      <p className="mt-1 text-sm text-slate-500">Results for {text(data.q)}</p>
      <section role="region" aria-label="Search results" className="mt-4 border-t border-slate-200">
        {results.length ? results.map(question => <SummaryRow key={question.id} question={question} />) : <p className="py-6 text-sm text-slate-500">We couldn't find anything for {text(data.q)}.</p>}
      </section>
    </Layout>
  );
}

type Tag = { name: string; description: string; count: number; related: string[] | string; watched?: boolean };

export function TagsPage({ data }: UiPageProps) {
  return (
    <Layout data={data} page="tags" current="tags">
      <section role="region" aria-label="Tags">
        <h1 className="text-2xl">Tags</h1>
        <p className="mt-2 text-sm text-slate-600">A tag is a keyword or label that categorizes your question with other, similar questions.</p>
        <div className="mt-4 grid grid-cols-3 gap-3">
          {list<Tag>(data.tags).map(tag => (
            <section key={tag.name} role="region" aria-label={`Tag ${tag.name}`} className="rounded border border-slate-200 p-3 text-sm">
              <a href={`/tags/${encodeURIComponent(tag.name)}`} className={tagLink}>{tag.name}</a>
              <p className="mt-2 text-slate-600">{tag.description}</p>
              <p className="mt-2 text-xs text-slate-500"><span role="status" aria-label="Question count">{tag.count}</span> questions</p>
            </section>
          ))}
        </div>
        <div className="mt-4 flex justify-end"><button data-testid="UI-tags-next" type="button" disabled className="rounded border border-slate-300 px-3 py-1.5 text-sm disabled:opacity-50">Next page</button></div>
      </section>
    </Layout>
  );
}

export function TagPage({ data }: UiPageProps) {
  const tag = (data.tag ?? null) as Tag | null;
  return (
    <Layout data={data} page="tag" current="questions" sidebar>
      {tag && (
        <>
          <section role="region" aria-label={`${capitalize(tag.name)} tag`} className="mb-6">
            <div className="flex items-center justify-between">
              <h1 className="text-2xl">Questions tagged [{tag.name}]</h1>
              {data.user ? <button data-testid="UI-watch" type="button" aria-pressed={tag.watched === true} className={primary}>{tag.watched ? "Unwatch tag" : "Watch tag"}</button> : null}
            </div>
            <p className="mt-2 text-sm text-slate-600">{tag.description}</p>
          </section>
          <section role="region" aria-label="Related tags" className="mb-6 text-sm">
            <h2 className="mb-2 font-semibold">Related Tags</h2>
            <div className="flex flex-wrap gap-2">{(Array.isArray(tag.related) ? tag.related : []).map(name => <a key={name} href={`/tags/${encodeURIComponent(name)}`} className={tagLink}>{name}</a>)}</div>
          </section>
          <Feed data={data} heading={`${tag.count} questions`} />
        </>
      )}
    </Layout>
  );
}

type User = { id: number; name: string; email: string; location: string; reputation: number };

export function UsersPage({ data }: UiPageProps) {
  return (
    <Layout data={data} page="users" current="users">
      <section role="region" aria-label="Users">
        <h1 className="text-2xl">Users</h1>
        <div className="mt-4 grid grid-cols-3 gap-4">
          {list<User>(data.users).map(user => (
            <div key={user.id} className="text-sm">
              <a href={`/users/${user.id}`} aria-label={`${user.name} ${user.email}`} className={link}><span className="font-medium">{user.name}</span> <span className="text-xs text-slate-500">{user.email}</span></a>
              <div className="text-xs text-slate-500">{user.location || "Earth"} · {user.reputation} reputation</div>
            </div>
          ))}
        </div>
      </section>
    </Layout>
  );
}

type Badge = { name: string; tier: string; description: string; count: number };

export function BadgesPage({ data }: UiPageProps) {
  const badges = list<Badge>(data.badges);
  return (
    <Layout data={data} page="badges" current="badges">
      <section role="region" aria-label="Badge catalog">
        <h1 className="text-2xl">Badges</h1>
        {["Gold", "Silver", "Bronze"].map(tier => (
          <section key={tier} role="region" aria-label={tier} className="mt-4">
            <h2 className="mb-2 text-lg font-semibold">{tier}</h2>
            <ul className="divide-y divide-slate-200 text-sm">{badges.filter(badge => badge.tier === tier).map(badge => (
              <li key={badge.name} className="flex items-center gap-4 py-2"><span className="w-40 font-medium">{badge.name}</span><span className="flex-1 text-slate-600">{badge.description}</span>
                <span><span role="status" aria-label={`Earn count ${badge.name}`}>{badge.count}</span> awarded</span></li>
            ))}</ul>
          </section>
        ))}
      </section>
    </Layout>
  );
}
