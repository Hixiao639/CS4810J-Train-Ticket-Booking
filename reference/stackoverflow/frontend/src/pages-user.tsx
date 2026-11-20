import type { UiPageProps } from "./ui-runtime";
import { btn, date, input, Layout, link, list, primary, text } from "./layout";

type Profile = { id: number; name: string; email: string; fullName: string; location: string; title: string; about: string; website: string; x: string; github: string; createdAt: string;
  owner: boolean; reputation: number; badges: { name: string; tier: string }[]; notification: string | null;
  answers: { id: number; body: string; accepted: boolean; score: number; questionId: number; questionTitle: string }[];
  questions: { id: number; title: string; views: number; score: number; answers: number }[];
  history: { id: number; delta: number; reason: string; questionId: number; questionTitle: string; createdAt: string }[];
  responses: { id: number; body: string; author: string; questionId: number; questionTitle: string }[];
  votes: { type: string; value: number; questionId: number; questionTitle: string; createdAt: string }[] | null };

const TABS = ["Summary", "Answers", "Questions", "Tags", "Articles", "Badges", "Following", "Bounties", "Reputation", "All actions", "Responses", "Votes"];

function History({ profile }: { profile: Profile }) {
  return (
    <section role="region" aria-label="Reputation history" className="text-sm">
      <h2 className="mb-2 font-semibold">Reputation history</h2>
      <ul className="divide-y divide-slate-200">{profile.history.map(event => (
        <li key={event.id} className="flex items-center gap-3 py-2"><span className={event.delta >= 0 ? "w-12 text-emerald-700" : "w-12 text-red-700"}>{event.delta >= 0 ? `+${event.delta}` : event.delta}</span>
          <span className="w-40">{event.reason}</span><a href={`/questions/${event.questionId}`} className={link}>{event.questionTitle}</a><span className="ml-auto text-xs text-slate-500">{date(event.createdAt)}</span></li>
      ))}</ul>
    </section>
  );
}

function Content({ profile, tab }: { profile: Profile; tab: string }) {
  if (tab === "Summary") return (
    <div className="space-y-4">
      <div className="text-sm">Reputation <span role="status" aria-label="Reputation" className="text-2xl font-semibold">{profile.reputation}</span></div>
      {profile.notification && <div role="status" aria-label="badge notification" className="rounded border border-emerald-300 bg-emerald-50 px-3 py-2 text-sm">You earned the {profile.notification} badge. Congratulations on the award!</div>}
      <section role="region" aria-label="Badges" className="text-sm"><h2 className="mb-1 font-semibold">Badges</h2>
        {profile.badges.length ? <ul className="flex flex-wrap gap-2">{profile.badges.map(badge => <li key={badge.name} className="rounded border border-slate-200 px-2 py-0.5">{badge.name} <span className="text-xs text-slate-500">{badge.tier}</span></li>)}</ul> : <p className="text-slate-500">No badges yet.</p>}
      </section>
      <section role="region" aria-label="Recent activity" className="text-sm"><h2 className="mb-1 font-semibold">Recent activity</h2>
        <ul className="space-y-1">{[...profile.questions.map(question => ({ key: `q${question.id}`, label: "asked", id: question.id, title: question.title })),
          ...profile.answers.map(answer => ({ key: `a${answer.id}`, label: "answered", id: answer.questionId, title: answer.questionTitle }))].slice(0, 10)
          .map(item => <li key={item.key}><span className="text-slate-500">{item.label}</span> <a href={`/questions/${item.id}`} className={link}>{item.title}</a></li>)}</ul>
        {!profile.questions.length && !profile.answers.length && <p className="text-slate-500">No recent activity.</p>}
      </section>
    </div>
  );
  if (tab === "Answers") return (
    <div className="text-sm">
      <div className="mb-3 flex gap-1">{["Score", "Activity", "Newest"].map(name => <button key={name} data-testid="UI-activity-sort" data-value={name} type="button" className={btn}>{name}</button>)}</div>
      <ul className="divide-y divide-slate-200">{profile.answers.map(answer => (
        <li key={answer.id} className="py-2"><a href={`/questions/${answer.questionId}`} className={link}>{answer.questionTitle}</a>
          <p className="text-slate-600">{answer.body}</p>
          <div className="text-xs text-slate-500">{answer.score} score {answer.accepted && <span className="ml-2 rounded bg-emerald-600 px-1.5 py-0.5 text-white">Accepted answer</span>}</div></li>
      ))}</ul>
      <div className="mt-3"><button data-testid="UI-activity-next" type="button" disabled className={btn}>Next page</button></div>
    </div>
  );
  if (tab === "Questions") return (
    <ul className="divide-y divide-slate-200 text-sm">{profile.questions.map(question => (
      <li key={question.id} className="flex items-center gap-4 py-2">
        <span><span role="status" aria-label="Score">{question.score}</span> votes</span>
        <span><span role="status" aria-label="Answer count">{question.answers}</span> answers</span>
        <span><span role="status" aria-label="View count">{question.views}</span> views</span>
        <a href={`/questions/${question.id}`} className={link}>{question.title}</a></li>
    ))}</ul>
  );
  if (tab === "Reputation") return <History profile={profile} />;
  if (tab === "Responses") return (
    <ul className="divide-y divide-slate-200 text-sm">{profile.responses.map(response => (
      <li key={response.id} className="py-2"><p>{response.body} – {response.author}</p><a href={`/questions/${response.questionId}`} className={link}>{response.questionTitle}</a></li>
    ))}</ul>
  );
  if (tab === "Votes" && profile.votes) return (
    <ul className="divide-y divide-slate-200 text-sm">{profile.votes.map((vote, index) => (
      <li key={index} className="flex gap-3 py-2"><span>{vote.value > 0 ? "upvote" : "downvote"} on {vote.type}</span><a href={`/questions/${vote.questionId}`} className={link}>{vote.questionTitle}</a></li>
    ))}</ul>
  );
  return <p className="text-sm text-slate-500">Nothing to show in {tab} yet.</p>;
}

export function UserPage({ data }: UiPageProps) {
  const profile = (data.profile ?? null) as Profile | null;
  const tab = text(data["profile.tab"]) || "Summary";
  const notice = text(data["profile.notice"]);
  return (
    <Layout data={data} page="user" current="users">
      {profile && (
        <div>
          <div className="flex items-start gap-4">
            <div aria-hidden="true" className="flex h-24 w-24 items-center justify-center rounded bg-orange-400 text-3xl text-white">{profile.name.slice(0, 1)}</div>
            <section role="region" aria-label="Public profile" className="flex-1">
              <h1 className="text-3xl">{profile.name}</h1>
              {profile.title && <p className="text-lg text-slate-600">{profile.title}</p>}
              <div className="mt-1 flex gap-4 text-sm text-slate-500">{profile.location && <span>{profile.location}</span>}<span>Member since {date(profile.createdAt)}</span></div>
              {profile.about && <p className="mt-2 text-sm">{profile.about}</p>}
            </section>
            {profile.owner && <button data-testid="UI-profile-edit" type="button" className={btn}>Edit profile</button>}
          </div>
          {notice && <div role="status" className="mt-3 rounded border border-emerald-300 bg-emerald-50 px-3 py-2 text-sm">{notice}</div>}
          <nav aria-label="Profile navigation" className="mt-4 flex gap-1 text-sm">
            {["Profile", "Activity", "Reputation"].map(name => <button key={name} data-testid="UI-profile-tab" data-value={name} type="button" className="rounded-full px-3 py-1 hover:bg-slate-100">{name}</button>)}
          </nav>
          <div className="mt-4 flex gap-6">
            <nav aria-label="Activity navigation" className="w-40 shrink-0 text-sm">
              <ul>{TABS.map(name => (
                <li key={name}><button data-testid="UI-activity-tab" data-value={name} type="button" aria-current={tab === name ? "page" : undefined}
                  disabled={name === "Votes" && !profile.owner} className={`block w-full rounded px-3 py-1.5 text-left disabled:opacity-40 ${tab === name ? "bg-orange-500 text-white" : "hover:bg-slate-100"}`}>{name}</button></li>
              ))}</ul>
            </nav>
            <section role="region" aria-label="Activity content" className="min-w-0 flex-1"><Content profile={profile} tab={tab} /></section>
          </div>
        </div>
      )}
    </Layout>
  );
}

const FIELDS: [string, string][] = [["name", "Display name"], ["fullName", "Full name"], ["location", "Location"], ["title", "Title"], ["about", "About me"], ["website", "Website"], ["x", "X"], ["github", "GitHub"]];

export function ProfileEditPage({ data }: UiPageProps) {
  return (
    <Layout data={data} page="profile-edit" current="users">
      <h1 className="text-2xl">Edit your profile</h1>
      <div className="mt-4 max-w-2xl space-y-4">
        {FIELDS.map(([key, label]) => (
          <div key={key}><label htmlFor={`profile-${key}`} className="mb-1 block text-sm font-semibold">{label}</label>
            {key === "about" ? <textarea id={`profile-${key}`} data-testid={`UI-profile-${key}`} rows={4} className={input} /> : <input id={`profile-${key}`} data-testid={`UI-profile-${key}`} className={input} />}</div>
        ))}
        {text(data["profileEdit.error"]) && <p className="text-sm text-red-700">{text(data["profileEdit.error"])}</p>}
        <div className="flex gap-2"><button data-testid="UI-profile-save" type="button" className={primary}>Save and copy changes to all public communities</button>
          <button data-testid="UI-profile-cancel" type="button" className={btn}>Cancel</button></div>
      </div>
    </Layout>
  );
}

export { list };
