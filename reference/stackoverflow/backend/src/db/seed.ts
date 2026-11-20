import type Database from "better-sqlite3";
import { hashPassword } from "../api/auth.js";

const BODY = "I am building a Node.js service and need a safe retry pattern for idempotent HTTP requests. I have already tried a simple timeout wrapper, but I need guidance on exponential backoff, duplicate suppression, timeout handling, and observability across intermittent failures in production. What patterns should I use and how should I structure retries so the client remains correct, debuggable, and safe for repeated delivery attempts?";
const RETRY = "How can I safely retry an idempotent HTTP request in Node.js?";
const HISTORY = "2026-07-15T12:00:00.000Z";
const ACCOUNTS = ["stack_user", "helpful_user", "activity_user", "profile_editor", "question_creator", "question_editor", "question_deleter",
  "question_upvoter", "question_downvoter", "answer_submitter", "answer_voter", "answer_accept_owner", "answer_edit_user", "answer_validation_user",
  "answer_delete_user", "question_comment_user", "comment_edit_user", "comment_delete_user", "comment_vote_user", "answer_comment_user",
  "comment_reply_user", "tag_watcher", "filter_user", "badge_user"];
const TAGS: [string, number, string][] = [["python", 20, "django,pandas,flask"], ["javascript", 15, "react,node.js,typescript"], ["node.js", 10, "http,retry,javascript"],
  ["http", 8, "node.js,retry,rest"], ["retry", 5, "http,node.js,resilience"], ["react", 4, "javascript,state"], ["django", 3, "python"], ["pandas", 3, "python"],
  ["flask", 2, "python"], ["typescript", 2, "javascript"], ["rest", 1, "http"], ["resilience", 1, "retry"], ["state", 1, "react"]];

export function seedDatabase(connection: Database.Database): void {
  if (connection.prepare('SELECT 1 FROM "User" LIMIT 1').get()) return;
  connection.transaction(() => {
    const password = hashPassword("Password123!");
    const users: Record<string, number> = {};
    const insertUser = connection.prepare('INSERT INTO "User" ("email", "name", "password_hash", "base_reputation", "created_at") VALUES (?, ?, ?, ?, ?)');
    for (const account of ACCOUNTS) {
      const helpful = account === "helpful_user";
      users[account] = Number(insertUser.run(`${account}@example.com`, helpful ? "Helpful User" : "Stack User", password, helpful ? 1250 : account === "activity_user" ? 216 : 101, "2026-01-15T09:00:00.000Z").lastInsertRowid);
    }
    connection.prepare('UPDATE "User" SET "full_name" = ?, "location" = ?, "title" = ?, "about" = ?, "website" = ?, "x" = ?, "github" = ? WHERE "id" = ?')
      .run("Existing User", "Beijing", "Developer", "Existing biography", "https://example.org", "https://x.com/example", "https://github.com/existing", users.profile_editor);
    const insertTag = connection.prepare('INSERT INTO "Tag" ("name", "description", "question_count", "related") VALUES (?, ?, ?, ?)');
    for (const [name, count, related] of TAGS) insertTag.run(name, `${name} programming questions`, count, related);

    const question = (title: string, author: string, tags: string[], options: { score?: number; views?: number; asked?: string; modified?: string; body?: string } = {}) => {
      const asked = options.asked ?? HISTORY;
      const id = Number(connection.prepare('INSERT INTO "Question" ("title", "body", "author_id", "base_score", "views", "asked_at", "modified_at") VALUES (?, ?, ?, ?, ?, ?, ?)')
        .run(title, options.body ?? BODY, users[author], options.score ?? 0, options.views ?? 0, asked, options.modified ?? asked).lastInsertRowid);
      tags.forEach((tag, position) => connection.prepare('INSERT INTO "QuestionTag" ("question_id", "tag", "position") VALUES (?, ?, ?)').run(id, tag, position));
      connection.prepare('INSERT INTO "Revision" ("post_type", "post_id", "title", "body", "tags", "summary", "author_id", "created_at") VALUES (\'question\', ?, ?, ?, ?, ?, ?, ?)')
        .run(id, title, options.body ?? BODY, tags.join(","), "Initial revision", users[author], asked);
      return id;
    };
    const answer = (questionId: number, author: string, body: string, options: { score?: number; at?: string; accepted?: boolean } = {}) => {
      const at = options.at ?? HISTORY;
      const id = Number(connection.prepare('INSERT INTO "Answer" ("question_id", "author_id", "body", "base_score", "created_at", "modified_at", "accepted") VALUES (?, ?, ?, ?, ?, ?, ?)')
        .run(questionId, users[author], body, options.score ?? 0, at, at, options.accepted ? 1 : 0).lastInsertRowid);
      connection.prepare('INSERT INTO "Revision" ("post_type", "post_id", "body", "summary", "author_id", "created_at") VALUES (\'answer\', ?, ?, ?, ?, ?)').run(id, body, "Initial revision", users[author], at);
      return id;
    };
    const comment = (postType: string, postId: number, author: string, body: string, at = HISTORY, votes = 0) =>
      Number(connection.prepare('INSERT INTO "Comment" ("post_type", "post_id", "author_id", "body", "created_at", "base_votes") VALUES (?, ?, ?, ?, ?, ?)')
        .run(postType, postId, users[author], body, at, votes).lastInsertRowid);

    const retry = question(RETRY, "helpful_user", ["node.js", "http", "retry"], { score: 7, views: 42, asked: "2026-07-01T08:00:00.000Z", modified: "2026-07-10T09:30:00.000Z" });
    answer(retry, "helpful_user", "Use exponential backoff together with an idempotency key so duplicate requests can be safely retried without creating duplicate side effects in downstream services.", { score: 4, at: "2026-07-02T10:00:00.000Z" });
    question("SO Upvote Question", "helpful_user", ["http"], { score: 7, views: 18 });
    question("SO Downvote Question", "helpful_user", ["http"], { score: 3, views: 9 });
    const sorting = question("SO Answer Sorting Question", "helpful_user", ["retry"], { score: 2, views: 25 });
    answer(sorting, "helpful_user", "Highest score answer: use bounded retries.", { score: 9, at: "2026-07-05T12:00:00.000Z" });
    answer(sorting, "stack_user", "Recent answer: log each retry attempt.", { score: 2, at: "2026-07-12T12:00:00.000Z" });
    const expanded = question("SO Expanded Comment Question", "helpful_user", ["retry"], { score: 1, views: 14 });
    for (let index = 1; index <= 7; index++) comment("question", expanded, index % 2 ? "helpful_user" : "stack_user", `Retry discussion comment ${index}`, `2026-07-15T12:0${index}:00.000Z`);
    const commentEdit = question("SO Comment Edit Question", "helpful_user", ["http"], { views: 6 });
    comment("question", commentEdit, "comment_edit_user", "Can you share what you tried so far?", "2026-07-21T12:00:00.000Z");
    const commentVote = question("SO Comment Vote Question", "helpful_user", ["http"], { views: 6 });
    comment("question", commentVote, "helpful_user", "Can you share what you tried so far?", HISTORY, 1);
    question("SO Python Unanswered Recent", "helpful_user", ["python"], { views: 12, asked: "2026-07-20T10:00:00.000Z" });
    const active = question("SO Python Answered Active", "helpful_user", ["python"], { score: 2, views: 30, asked: "2026-07-10T10:00:00.000Z", modified: "2026-07-21T11:00:00.000Z" });
    answer(active, "helpful_user", "Use a virtual environment per project and pin dependencies.", { score: 1, at: "2026-07-21T11:00:00.000Z" });
    const react = question("How does React state update?", "helpful_user", ["react", "javascript"], { score: 5, views: 120, asked: "2026-07-03T09:00:00.000Z", modified: "2026-07-08T09:00:00.000Z",
      body: "When I call setState several times in one event handler, React state does not update the way I expect. How does React batch and apply state updates, and how should I read the latest value?" });
    const reactAnswer = answer(react, "activity_user", "Batch state updates safely. Use the functional updater form so each update reads the latest state.", { score: 6, at: "2026-07-04T09:00:00.000Z", accepted: true });
    comment("answer", reactAnswer, "helpful_user", "Check the state updater callback.", "2026-07-04T10:00:00.000Z");
    const owned = question("SO Activity Owned Question", "activity_user", ["javascript"], { score: 3, views: 11, asked: "2026-07-06T09:00:00.000Z" });
    answer(owned, "helpful_user", "Profile the render path before optimizing.", { score: 1, at: "2026-07-07T09:00:00.000Z" });

    // Owner-private history for activity_user: earlier question upvote, later answer upvote; a private upvote on the retry question.
    const event = connection.prepare('INSERT INTO "RepEvent" ("user_id", "delta", "reason", "question_id", "seeded", "created_at") VALUES (?, ?, ?, ?, 1, ?)');
    event.run(users.activity_user, 5, "question upvoted", owned, "2026-07-08T09:00:00.000Z");
    event.run(users.activity_user, 10, "answer upvoted", react, "2026-07-09T09:00:00.000Z");
    connection.prepare('INSERT INTO "Vote" ("user_id", "post_type", "post_id", "value", "created_at") VALUES (?, \'question\', ?, 1, ?)').run(users.activity_user, retry, "2026-07-11T09:00:00.000Z");
    connection.prepare('UPDATE "Question" SET "base_score" = "base_score" - 1 WHERE "id" = ?').run(retry);

    const badge = connection.prepare('INSERT INTO "Badge" ("name", "tier", "description", "earn_count") VALUES (?, ?, ?, ?)');
    for (const row of [["Great Answer", "Gold", "Recognizes a great answer", 2], ["Famous Question", "Gold", "Recognizes a famous question", 1],
      ["Good Answer", "Silver", "Recognizes a good answer", 3], ["Good Question", "Silver", "Recognizes a good question", 4],
      ["Teacher", "Bronze", "Recognizes a helpful first answer", 5], ["Student", "Bronze", "Recognizes a first well-received question", 7]] as const) badge.run(...row);
    const award = connection.prepare('INSERT INTO "UserBadge" ("user_id", "badge", "notified", "awarded_at") VALUES (?, ?, ?, ?)');
    award.run(users.badge_user, "Teacher", 0, "2026-07-20T09:00:00.000Z");
    award.run(users.helpful_user, "Teacher", 1, "2026-03-01T09:00:00.000Z");
    award.run(users.helpful_user, "Good Answer", 1, "2026-05-01T09:00:00.000Z");
    award.run(users.activity_user, "Teacher", 1, "2026-07-05T09:00:00.000Z");
  })();
}
