import { execFileSync, spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { createWriteStream } from "node:fs";
import { mkdir, readFile, readdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";

const [root, suite, ...taskNames] = process.argv.slice(2);
const competition = process.env.PI_ARCBENCH_COMPETITION ?? "arc-bench-lite";
if (!root || !suite || taskNames.length === 0) {
  throw new Error(
    "Usage: node --env-file=<credentials> run-local.mjs <evidence-dir> <run-name> <task> ...",
  );
}
if (!["arc-bench-lite", "arc-bench-web"].includes(competition)) {
  throw new Error(`Unsupported ARC-Bench competition: ${competition}`);
}

const highTasks = new Set(
  (process.env.PI_ARCBENCH_HIGH_TASKS ?? "")
    .split(",")
    .map((name) => name.trim())
    .filter(Boolean),
);
const image = process.env.PI_ARCBENCH_IMAGE ?? "pi-arcbench:1.10.0";
const captureImplementation =
  process.env.PI_ARCBENCH_CAPTURE_IMPLEMENTATION === "1";
const imageId = execFileSync(
  "docker",
  ["image", "inspect", "--format", "{{.Id}}", image],
  {
    encoding: "utf8",
  },
).trim();

for (const task of taskNames) {
  if (!/^[a-z0-9-]+$/.test(task) || !/^[a-z0-9-]+$/.test(suite))
    throw new Error("Invalid task or run name");
  const input = resolve(root, "inputs", `${competition}--${task}`);
  const evidence = resolve(root, "runs", suite, task);
  const app = resolve(evidence, "app");
  const checkpoint = resolve(evidence, "implementation");
  const requirementSha256 = createHash("sha256")
    .update(await readFile(resolve(input, "requirements.yaml")))
    .digest("hex");
  await mkdir(evidence, { recursive: true });
  await mkdir(app);
  if (captureImplementation) await mkdir(checkpoint);
  const modelEnv = [
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "MODEL",
    "MODEL_REASONING",
    "MAX_OUTPUT_TOKENS",
    "ARC_MAX_MINUTES",
    "ARC_REVIEW_ROUNDS",
    "ARC_TOOL_OUTPUT_CHARS",
    "ARC_TOKEN_OPTS",
    "ARC_CACHE_AFFINITY",
  ];
  const reasoning = highTasks.has(task)
    ? "high"
    : (process.env.MODEL_REASONING ?? "low");
  const log = createWriteStream(resolve(evidence, "generation.log"));
  const start = Date.now();
  console.log(`[${task}] started`);
  const child = spawn(
    "docker",
    [
      "run",
      "--rm",
      "--init",
      "--name",
      `pi-${suite}-${task}`,
      ...modelEnv.flatMap((name) => ["-e", name]),
      "--mount",
      `type=bind,source=${input},target=/requirements,readonly`,
      "--mount",
      `type=bind,source=${app},target=/app`,
      ...(captureImplementation
        ? [
            "--mount",
            `type=bind,source=${checkpoint},target=/implementation`,
            "-e",
            "PI_ARCBENCH_IMPLEMENTATION_CHECKPOINT_DIR=/implementation",
          ]
        : []),
      imageId,
      "/requirements",
      "--output-dir",
      "/app",
    ],
    {
      env: { ...process.env, MODEL_REASONING: reasoning },
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
  child.stdout.pipe(log, { end: false });
  child.stderr.pipe(log, { end: false });
  const outcome = await new Promise((done, fail) => {
    child.once("error", fail);
    child.once("close", (code, signal) => done({ code, signal }));
  }).finally(() => new Promise((done) => log.end(done)));
  const result = {
    task,
    competition,
    image,
    imageId,
    requirementSha256,
    model: process.env.MODEL ?? "deepseek-flash",
    modelHost: process.env.OPENAI_BASE_URL
      ? new URL(process.env.OPENAI_BASE_URL).hostname
      : null,
    thinkingLevel: reasoning,
    maxMinutes: Number(process.env.ARC_MAX_MINUTES ?? 180),
    reviewRounds: Number(process.env.ARC_REVIEW_ROUNDS ?? 3),
    maxOutputTokens: Number(process.env.MAX_OUTPUT_TOKENS ?? 32768),
    elapsedSeconds: (Date.now() - start) / 1000,
    implementationCheckpoint:
      captureImplementation && (await readdir(checkpoint)).length
        ? "implementation"
        : null,
    ...outcome,
    files: await readdir(app),
  };
  await writeFile(
    resolve(evidence, "generation-result.json"),
    JSON.stringify(result, null, 2) + "\n",
  );
  console.log(`[${task}] finished with code ${outcome.code}; ${evidence}`);
  if (outcome.code !== 0) process.exitCode = 1;
}
