import type { UiPageProps } from "./ui-runtime";
import { btn, date, input, Layout, link, list, Markdown, primary, sessionUser, tagLink, text, type Data } from "./layout";

type Comment = { id: number; body: string; createdAt: string; edited: boolean; votes: number; author: string; mine: boolean; editable: boolean; voted: boolean; replies: Comment[] };
type Author = { id: number; name: string; reputation: number; badges: number; createdAt: string };
type Answer = { id: number; body: string; createdAt: string; modifiedAt: string; edited: boolean; accepted: boolean; score: number; vote: number; author: Author; mine: boolean; comments: Comment[] };
type Question = { id: number; title: string; body: string; askedAt: string; modifiedAt: string; views: number; edited: boolean; tags: string[]; score: number; vote: number; author: Author; mine: boolean; comments: Comment[]; answers: Answer[] };

function AuthorCard({ author, verb, at }: { author: Author; verb: string; at: string }) {
  return (
    <section role="region" aria-label="Author" className="w-52 rounded bg-sky-50 p-2 text-xs text-slate-600">
      <div>{verb} {date(at)}</div>
      <div className="mt-1 flex items-center gap-2">
        <img alt={`${author.name} avatar`} className="h-8 w-8 rounded" src={`data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='32' height='32'><rect width='32' height='32' fill='%23f48024'/></svg>`} />
        <div>
          <a href={`/users/${author.id}`} className={link}>{author.name}</a>
          <div><span role="status" aria-label="Reputation" className="font-semibold">{author.reputation}</span> reputation · {author.badges} badges</div>
        </div>
      </div>
    </section>
  );
}

function Votes({ type, id, score, vote }: { type: string; id: number; score: number; vote: number }) {
  const arrow = "flex h-9 w-9 items-center justify-center rounded-full border border-slate-300 hover:bg-orange-50";
  return (
    <div className="flex w-12 shrink-0 flex-col items-center gap-1">
      <button data-testid="UI-vote" data-value={`${type}:${id}:up`} type="button" aria-label="Up vote" aria-pressed={vote === 1} className={`${arrow} ${vote === 1 ? "bg-orange-100 text-orange-600" : ""}`}>▲</button>
      <span role="status" aria-label="Score" className="text-lg font-semibold">{score}</span>
      <button data-testid="UI-vote" data-value={`${type}:${id}:down`} type="button" aria-label="Down vote" aria-pressed={vote === -1} className={`${arrow} ${vote === -1 ? "bg-orange-100 text-orange-600" : ""}`}>▼</button>
    </div>
  );
}

function CommentItem({ comment, data }: { comment: Comment; data: Data }) {
  const editing = text(data["commentEdit.id"]) === String(comment.id);
  const replying = text(data["reply.target"]) === String(comment.id);
  return (
    <li>
      <section role="region" aria-label={`Comment ${comment.body}`} className="border-b border-slate-100 py-2 text-sm">
        <div className="flex items-start gap-2">
          <button data-testid="UI-comment-vote" data-value={String(comment.id)} type="button" aria-label="Up vote" aria-pressed={comment.voted} className={`text-xs ${comment.voted ? "text-orange-600" : "text-slate-400"}`}>▲</button>
          <span role="status" aria-label="Comment votes" className="w-4 text-xs text-slate-500">{comment.votes}</span>
          {editing ? (
            <form data-testid="UI-comment-edit-form" className="flex-1">
              <input data-testid="UI-comment-edit-input" aria-label="Comment" defaultValue={comment.body} className={input} />
            </form>
          ) : (
            <div className="flex-1">
              <span>{comment.body}</span> – <span className="text-sky-700">{comment.author}</span> <span className="text-slate-400">{date(comment.createdAt)}</span>
              {comment.edited && <span className="ml-1 text-slate-400">(edited)</span>}
            </div>
          )}
        </div>
        {!editing && (
          <div className="ml-10 mt-1 flex gap-3 text-xs text-slate-500">
            <button data-testid="UI-comment-reply" data-value={String(comment.id)} type="button" className="hover:text-slate-800">Reply</button>
            {comment.editable && <button data-testid="UI-comment-edit" data-value={String(comment.id)} type="button" className="hover:text-slate-800">Edit</button>}
            {comment.mine && <button data-testid="UI-comment-delete" data-value={String(comment.id)} type="button" className="hover:text-red-700">Delete</button>}
          </div>
        )}
        {(comment.replies.length > 0 || replying) && (
          <section role="region" aria-label="Replies" className="ml-10 mt-2 border-l-2 border-slate-200 pl-3">
            <ul>{comment.replies.map(reply => (
              <li key={reply.id} className="py-1 text-sm"><span className="text-sky-700">@{comment.author}</span> {reply.body} – <span className="text-sky-700">{reply.author}</span> <span className="text-slate-400">{date(reply.createdAt)}</span></li>
            ))}</ul>
            {replying && (
              <div className="mt-2 flex gap-2">
                <input data-testid="UI-reply-input" aria-label="Reply" className={input} />
                <button data-testid="UI-reply-add" type="button" className={btn}>Add Reply</button>
              </div>
            )}
          </section>
        )}
      </section>
    </li>
  );
}

function Comments({ postKey, comments, data }: { postKey: string; comments: Comment[]; data: Data }) {
  const expanded = list<string>(data["comments.expanded"]).includes(postKey);
  const shown = expanded ? comments : comments.slice(0, 5);
  const hidden = comments.length - shown.length;
  return (
    <section role="region" aria-label="Comments" className="mt-3 border-t border-slate-200 pt-2">
      <ul>{shown.map(comment => <CommentItem key={comment.id} comment={comment} data={data} />)}</ul>
      {hidden > 0 && <button data-testid="UI-comments-more" data-value={postKey} type="button" className="mt-1 text-xs text-sky-700">{`Show ${hidden} more comment${hidden === 1 ? "" : "s"}`}</button>}
      {text(data["comment.target"]) === postKey ? (
        <form data-testid="UI-comment-form" className="mt-2">
          <input data-testid="UI-comment-input" aria-label="Comment" placeholder="Use comments to ask for more information or suggest improvements." className={input} />
        </form>
      ) : (
        <button data-testid="UI-comment-open" data-value={postKey} type="button" className="mt-2 text-xs text-slate-500 hover:text-sky-700">Add a comment</button>
      )}
    </section>
  );
}

function AnswerView({ answer, question, data }: { answer: Answer; question: Question; data: Data }) {
  const editing = text(data["answerEdit.id"]) === String(answer.id);
  const user = sessionUser(data);
  return (
    <section role="region" aria-label={`Answer by ${answer.author.name}`} className={`flex gap-4 border-b border-slate-200 py-6 ${answer.accepted ? "border-l-4 border-l-emerald-500 pl-3" : ""}`}>
      <div className="flex flex-col items-center gap-2">
        <Votes type="answer" id={answer.id} score={answer.score} vote={answer.vote} />
        {answer.accepted
          ? <button data-testid="UI-accept" data-value={String(answer.id)} type="button" disabled={!question.mine} className="text-2xl text-emerald-600 disabled:cursor-default" aria-label="Accepted answer" title="Accepted answer">✔</button>
          : question.mine && <button data-testid="UI-accept" data-value={String(answer.id)} type="button" className="text-2xl text-slate-300 hover:text-emerald-600" aria-label="Accept answer" title="Accept answer">✔</button>}
      </div>
      <div className="min-w-0 flex-1">
        {editing ? (
          <div className="space-y-3">
            <label htmlFor="answer-edit-body" className="block text-sm font-semibold">Body</label>
            <textarea id="answer-edit-body" data-testid="UI-answer-edit-body" rows={6} className={input} />
            {text(data["answerEdit.error"]) && <p className="text-sm text-red-700">{text(data["answerEdit.error"])}</p>}
            <label htmlFor="answer-edit-summary" className="block text-sm font-semibold">Edit Summary</label>
            <input id="answer-edit-summary" data-testid="UI-answer-edit-summary" className={input} />
            <div className="flex gap-2"><button data-testid="UI-answer-save" type="button" className={primary}>Save edits</button><button data-testid="UI-answer-cancel" type="button" className={btn}>Cancel</button></div>
          </div>
        ) : (
          <div className="text-base"><Markdown source={answer.body} /></div>
        )}
        <div className="mt-3 flex items-start justify-between">
          <div className="flex gap-3 text-sm text-slate-500">
            <button data-testid="UI-share" type="button">Share</button>
            {answer.mine && <button data-testid="UI-answer-edit" data-value={String(answer.id)} type="button">Edit</button>}
            {answer.mine && !answer.accepted && <button data-testid="UI-answer-delete" data-value={String(answer.id)} type="button">Delete</button>}
            <button data-testid="UI-timeline" data-value={`answer:${answer.id}`} type="button">Timeline</button>
            {!user && <span className="sr-only">Log in to vote</span>}
          </div>
          <div className="text-right">
            {answer.edited && <div className="mb-1 text-xs text-sky-700">edited {date(answer.modifiedAt)}</div>}
            <AuthorCard author={answer.author} verb="answered" at={answer.createdAt} />
          </div>
        </div>
        <Comments postKey={`answer:${answer.id}`} comments={answer.comments} data={data} />
      </div>
    </section>
  );
}

const ORDERS: Record<string, (a: Answer, b: Answer) => number> = {
  score: (a, b) => b.score - a.score || a.id - b.id,
  trending: (a, b) => b.score - a.score || b.modifiedAt.localeCompare(a.modifiedAt),
  modified: (a, b) => b.modifiedAt.localeCompare(a.modifiedAt) || b.id - a.id,
};

export function Page({ data }: UiPageProps) {
  const question = (data.question ?? null) as Question | null;
  const sort = text(data["answers.sort"]) || "modified";
  const timeline = (data.timeline ?? null) as { label: string; revisions: { id: number; title: string; body: string; tags: string; summary: string; createdAt: string; author: string }[] } | null;
  const confirm = (data.confirm ?? null) as { type: string } | null;
  const answers = question ? [...question.answers].sort(ORDERS[sort] ?? ORDERS.modified) : [];
  return (
    <Layout data={data} page="question" current="questions">
      {question && (
        <article>
          <div className="flex items-start justify-between gap-4 border-b border-slate-200 pb-3">
            <h1 className="text-2xl">{question.title}</h1>
            <button data-testid="UI-ask" type="button" className={primary}>Ask Question</button>
          </div>
          <div className="flex gap-6 py-2 text-sm text-slate-500">
            <div>Asked <span role="status" aria-label="Asked" className="text-slate-800">{date(question.askedAt)}</span></div>
            <div>Modified <span role="status" aria-label="Modified" className="text-slate-800">{date(question.modifiedAt)}</span></div>
            <div>Viewed <span role="status" aria-label="View count" className="text-slate-800">{question.views}</span> times</div>
          </div>
          <section role="region" aria-label="Question post" className="flex gap-4 py-4">
            <div className="flex flex-col items-center gap-2">
              <Votes type="question" id={question.id} score={question.score} vote={question.vote} />
              <button data-testid="UI-save-post" type="button" className="text-xs text-slate-500">Save</button>
              <button data-testid="UI-timeline" data-value={`question:${question.id}`} type="button" className="text-xs text-slate-500">Timeline</button>
            </div>
            <div className="min-w-0 flex-1">
              <div className="text-base"><Markdown source={question.body} /></div>
              <div className="mt-3 flex flex-wrap gap-1">{question.tags.map(tag => <a key={tag} href={`/tags/${encodeURIComponent(tag)}`} className={tagLink}>{tag}</a>)}</div>
              <div className="mt-4 flex items-start justify-between">
                <div className="flex gap-3 text-sm text-slate-500">
                  <button data-testid="UI-share" type="button">Share</button>
                  <button data-testid="UI-question-edit" type="button">Edit</button>
                  <button data-testid="UI-follow" type="button">Follow</button>
                  {question.mine && <button data-testid="UI-question-delete" type="button">Delete</button>}
                </div>
                <div className="text-right">
                  {question.edited && <div className="mb-1 text-xs text-sky-700">edited {date(question.modifiedAt)}</div>}
                  <AuthorCard author={question.author} verb="asked" at={question.askedAt} />
                </div>
              </div>
              <Comments postKey={`question:${question.id}`} comments={question.comments} data={data} />
            </div>
          </section>

          {timeline && (
            <section role="region" aria-label="Revision history" className="my-4 rounded border border-slate-300 bg-slate-50 p-4 text-sm">
              <div className="mb-2 flex justify-between"><h2 className="font-semibold">Timeline for {timeline.label}</h2><button data-testid="UI-timeline-close" type="button" className={btn}>Close</button></div>
              <ol className="space-y-3">{timeline.revisions.map((revision, index) => (
                <li key={revision.id} className="rounded border border-slate-200 bg-white p-3">
                  <div className="font-medium">Revision {timeline.revisions.length - index}: {revision.summary}</div>
                  <div className="text-xs text-slate-500">{revision.author} · {date(revision.createdAt)}</div>
                  {revision.title && <div className="mt-1 font-medium">{revision.title}</div>}
                  <p className="mt-1 whitespace-pre-wrap">{revision.body}</p>
                  {revision.tags && <div className="mt-1 text-xs text-slate-500">Tags: {revision.tags}</div>}
                </li>
              ))}</ol>
            </section>
          )}

          <section role="region" aria-label="Answers" className="mt-4">
            <div className="flex items-center justify-between border-b border-slate-200 pb-3">
              <h2 className="text-xl"><span role="status" aria-label="Answer count">{answers.length}</span> Answers</h2>
              <label className="flex items-center gap-2 text-sm">Sorted by:
                <select data-testid="UI-answers-sort" aria-label="Sorted by" defaultValue={sort} className="rounded border border-slate-300 px-2 py-1">
                  <option value="score">Highest score</option><option value="trending">Trending</option><option value="modified">Date modified</option>
                </select>
              </label>
            </div>
            {answers.map(answer => <AnswerView key={answer.id} answer={answer} question={question} data={data} />)}
          </section>

          <div className="mt-6">
            <label htmlFor="your-answer" className="mb-2 block text-lg">Your Answer</label>
            <textarea id="your-answer" data-testid="UI-answer-input" rows={8} className={input} />
            {text(data["answer.error"]) && <p className="mt-1 text-sm text-red-700">{text(data["answer.error"])}</p>}
            <button data-testid="UI-answer-post" type="button" className={`${primary} mt-3`}>Post Your Answer</button>
          </div>

          {confirm && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
              <div role="dialog" aria-modal="true" aria-label="Confirm deletion" className="w-[28rem] rounded bg-white p-6 shadow-xl">
                <h2 className="text-lg font-semibold">Delete {confirm.type}?</h2>
                <p className="mt-2 text-sm text-slate-600">{confirm.type === "question" ? "Deleting this question removes it from public question lists and search. This cannot be undone." : "Deleting this answer removes it from the question and reverses reputation earned from its votes."}</p>
                <div className="mt-4 flex justify-end gap-2"><button data-testid="UI-confirm-cancel" type="button" className={btn}>Cancel</button>
                  <button data-testid="UI-confirm-delete" type="button" className="rounded bg-red-600 px-3 py-2 text-sm text-white hover:bg-red-700">Confirm deletion</button></div>
              </div>
            </div>
          )}
        </article>
      )}
    </Layout>
  );
}
