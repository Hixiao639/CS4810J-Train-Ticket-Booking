import { access, mkdir, mkdtemp, readdir, readFile, readlink, realpath, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import {
	createAgentSession,
	DefaultResourceLoader,
	type ExtensionFactory,
	ModelRuntime,
	SessionManager,
	SettingsManager,
} from "@earendil-works/pi-coding-agent";
import { LineCounter, isMap, isScalar, isSeq, parseDocument, stringify } from "yaml";

const provider = "benchmark";
const outputFiles = ["frontend/package.json", "backend/package.json"];
const tokenOptionNames = ["quiet", "compact", "batch", "focused-review"] as const;
type TokenOption = (typeof tokenOptionNames)[number];

const quietGuide =
	"Keep command output small. Install dependencies with npm ci or npm install using --no-audit --no-fund --loglevel=error. Pipe builds, tests, servers, and logs through tail or grep so that each command prints only errors, failures, and a short summary. Use curl -s and limit response bodies with head. Never print node_modules contents, lock files, or minified bundles.";
const batchGuide =
	"Use fewer, larger steps. Write several related small files in consecutive tool calls without inspecting each one in between. Do not read back or cat a file you just wrote. Combine related checks such as build, startup, and health requests into one bash command.";
const focusedReviewGuide =
	"Keep review output compact. Make the check script print one line per failed check and a final pass count, not full page contents. After fixing a failure, rerun only the failed checks plus one smoke check of the main entry flow instead of the whole suite.";

function withTokenGuides(prompt: string, options: Set<TokenOption>, stage: "implement" | "review"): string {
	const guides = [
		options.has("quiet") ? quietGuide : "",
		options.has("batch") ? batchGuide : "",
		stage === "review" && options.has("focused-review") ? focusedReviewGuide : "",
	].filter(Boolean);
	return guides.length ? `${prompt}\n\n${guides.join("\n\n")}` : prompt;
}

async function structureFindings(root: string): Promise<string[]> {
	const findings: string[] = [];
	const visit = async (directory: string): Promise<void> => {
		let entries;
		try {
			entries = await readdir(directory, { withFileTypes: true });
		} catch {
			return;
		}
		for (const entry of entries) {
			if (["node_modules", "dist", "build", ".git"].includes(entry.name)) continue;
			const path = join(directory, entry.name);
			if (entry.isDirectory()) {
				await visit(path);
				continue;
			}
			if (!/\.(?:[cm]?[jt]sx?|html|vue|svelte)$/.test(entry.name)) continue;
			const text = await readFile(path, "utf8");
			if (!/role=["'{]+region/.test(text)) continue;
			const wrappers = [...text.matchAll(/<(section|article|fieldset|details)\b([^>]*)>/g)].filter(
				(match) => !/aria-label|aria-labelledby/.test(match[2]),
			);
			if (wrappers.length) {
				findings.push(`${relative(root, path)}: ${wrappers.length} unnamed ${[...new Set(wrappers.map((match) => match[1]))].join("/")} wrapper(s) in a file that also renders role="region" areas`);
			}
		}
	};
	await visit(join(root, "frontend"));
	return findings.slice(0, 20);
}

function withStructureFindings(prompt: string, findings: string[]): string {
	if (!findings.length) return prompt;
	return `${prompt}\n\nA static structure scan found unnamed section-like wrappers around named areas. Such a wrapper can be matched as an extra container for a nested area's heading, so a named area then resolves to two elements. Replace page-level or multi-area wrappers with div, or give the wrapper its own distinct name:\n- ${findings.join("\n- ")}`;
}

function limitBashOutput(
	pi: Parameters<ExtensionFactory>[0],
	limit: number,
	directory: string,
	stats: { truncated: number; droppedChars: number },
) {
	pi.on("tool_result", async (event) => {
		if (event.toolName !== "bash" || event.content.some((part) => part.type !== "text")) return;
		const text = event.content.map((part) => (part.type === "text" ? part.text : "")).join("\n");
		if (text.length <= limit) return;
		const file = join(directory, `${event.toolCallId.replace(/[^A-Za-z0-9_-]/g, "_")}.log`);
		await writeFile(file, text);
		const headChars = Math.floor(limit / 4);
		const tailChars = limit - headChars;
		const omitted = text.length - headChars - tailChars;
		stats.truncated += 1;
		stats.droppedChars += omitted;
		return {
			content: [
				{
					type: "text" as const,
					text: `${text.slice(0, headChars)}\n\n[... ${omitted} characters omitted; full output saved to ${file}. Use grep, head, tail, or sed -n on that file if you need the omitted part. Prefer quieter commands. ...]\n\n${text.slice(-tailChars)}`,
				},
			],
		};
	});
}

interface RequirementSection {
	id: string;
	name: string;
	description?: { text?: string };
	children?: RequirementSection[];
}

async function writeModuleFiles(root: RequirementSection, directory: string) {
	const descriptions: { text?: string }[] = [];
	function visit(section: RequirementSection) {
		if (typeof section.description?.text === "string") descriptions.push(section.description);
		for (const child of section.children ?? []) visit(child);
	}
	visit(root);

	const counts = new Map<string, number>();
	for (const description of descriptions) {
		for (const paragraph of description.text!.split(/(\n[ \t]*\n)/)) {
			if (paragraph.length >= 120) counts.set(paragraph, (counts.get(paragraph) ?? 0) + 1);
		}
	}
	const shared = new Map<string, string>();
	for (const [paragraph, count] of counts) {
		if (count > 1) shared.set(paragraph, `Shared requirement ${shared.size + 1}`);
	}
	for (const description of descriptions) {
		description.text = description.text!.split(/(\n[ \t]*\n)/)
			.map((paragraph) => shared.has(paragraph) ? `[See ${shared.get(paragraph)} in shared.md]` : paragraph)
			.join("");
	}

	await mkdir(directory);
	const sharedPath = join(directory, "shared.md");
	await writeFile(sharedPath, [...shared].map(([text, label]) => `## ${label}\n\n${text}\n`).join("\n"));
	const { children = [], ...overview } = root;
	const yamlOptions = { lineWidth: 0, indentSeq: false };
	await writeFile(join(directory, "overview.yaml"), stringify(overview, yamlOptions));
	const moduleFiles: ModuleFile[] = [];
	const modules = await Promise.all(children.map(async (section, i) => {
		const file = `module-${i + 1}.yaml`;
		const text = stringify(section, yamlOptions);
		await writeFile(join(directory, file), text);
		moduleFiles[i] = { slug: `module-${i + 1}`, file: join(directory, file), title: `${section.id} ${section.name}`, bytes: text.length };
		return `- ${file} — ${section.id} ${section.name}`;
	}));
	await writeFile(join(directory, "README.md"), ["Read overview.yaml and shared.md first.", "", ...modules].join("\n") + "\n");
	return { directory, moduleFiles };
}

interface ModuleFile {
	slug: string;
	file: string;
	title: string;
	bytes: number;
}

async function runStage(
	session: Awaited<ReturnType<typeof createAgentSession>>["session"],
	prompt: string,
	isExpired: () => boolean,
): Promise<void> {
	await session.prompt(prompt);
	for (let retries = 0; !isExpired(); retries++) {
		const last = session.messages.findLast((message) => message.role === "assistant");
		if (last?.stopReason !== "error") return;
		const error = last.errorMessage ?? "Pi provider error";
		// The benchmark gateway sometimes wraps an upstream network EOF in an HTTP 400.
		const transient =
			(error.includes("proxy_error") && /\b(?:EOF|ECONNRESET)\b/i.test(error)) ||
			/\b(?:429|500|502|503|504)\b|rate.?limit|too many requests|overloaded|timed? ?out|ECONNRESET|socket hang up|connection error|other side closed|UND_ERR|abnormal or unreachable|try again/i.test(error);
		if (retries === 8 || !transient) {
			throw new Error(error);
		}
		console.log(`[pi] Retrying after transient provider error (${retries + 1}/8)`);
		await delay(Math.min(60_000, 3000 * 2 ** retries));
		if (isExpired()) return;
		await session.prompt(
			"The previous model response was interrupted. Inspect the output and continue the active task from the existing files. Check the last tool action before repeating it.",
		);
	}
}

async function writeScenarioIndex(requirements: string, agentDir: string) {
	const source = await readFile(requirements, "utf8");
	const lines = new LineCounter();
	const document = parseDocument(source, { lineCounter: lines });
	if (document.errors.length || !isMap(document.contents)) return;

	const sections: string[] = [];
	const prerequisiteScenarios = new Map<string, Set<number>>();
	let scenarioCount = 0;
	function visit(node: unknown, depth: number) {
		if (!isMap(node) || !node.range) return;
		const id = node.get("id");
		const name = node.get("name");
		if (typeof id !== "string" || typeof name !== "string") return;
		const indent = "  ".repeat(depth);
		sections.push(`${indent}- ${id} ${name} (line ${lines.linePos(node.range[0]).line})`);
		const scenarios = node.get("scenarios", true);
		if (isSeq(scenarios)) {
			for (const scenario of scenarios.items) {
				if (!isMap(scenario) || !scenario.range) continue;
				const title = scenario.get("name", true);
				if (!isScalar(title) || typeof title.value !== "string") continue;
				const scenarioLine = lines.linePos(scenario.range[0]).line;
				sections.push(`${indent}  - ${title.value} (line ${scenarioLine})`);
				const steps = scenario.get("steps", true);
				const firstStep = isSeq(steps) ? steps.items[0] : undefined;
				const given = isMap(firstStep) ? firstStep.get("Given") : undefined;
				if (typeof given === "string") {
					const setup = given.split("\n")[0].trim().replace(/^Given:\s*/i, "");
					if (setup) {
						const occurrences = prerequisiteScenarios.get(setup) ?? new Set<number>();
						occurrences.add(scenarioLine);
						prerequisiteScenarios.set(setup, occurrences);
					}
				}
				scenarioCount++;
			}
		}
		const children = node.get("children", true);
		if (isSeq(children)) {
			for (const child of children.items) visit(child, depth + 1);
		}
	}
	visit(document.contents, 0);
	if (!scenarioCount) return;
	const index = join(agentDir, "scenarios.md");
	const repeatedSetups = [...prerequisiteScenarios]
		.filter(([, occurrences]) => occurrences.size > 1)
		.sort(([, first], [, second]) => second.size - first.size)
		.slice(0, 24)
		.map(([setup, occurrences]) => `- ${setup} (scenario lines ${[...occurrences].join(", ")})`);
	const setupIndex = repeatedSetups.length ? `\n## Repeated scenario starting conditions\n\n${repeatedSetups.join("\n")}\n` : "";
	await writeFile(index, `# ${scenarioCount} scenarios in ${requirements}\n\n${sections.join("\n")}\n${setupIndex}`);

	const contractLines = new Map<string, Set<number>>();
	for (const match of source.matchAll(/"([^"\r\n]+)"\s*\(role=([a-z][a-z0-9-]*)\)/gi)) {
		const contract = `${match[2]} ${JSON.stringify(match[1])}`;
		const firstLine = lines.linePos(match.index).line;
		const occurrences = contractLines.get(contract) ?? new Set<number>();
		occurrences.add(firstLine);
		contractLines.set(contract, occurrences);
	}
	const contracts = contractLines.size ? join(agentDir, "ui-contracts.md") : undefined;
	if (contracts) {
		const entries = [...contractLines].map(([contract, occurrences]) => `- ${contract} (lines ${[...occurrences].join(", ")})`);
		await writeFile(contracts, `# Explicit control roles in ${requirements}\n\n${entries.join("\n")}\n`);
	}
	console.log(`[pi] Indexed ${scenarioCount} requirement scenarios and ${contractLines.size} control roles`);
	const split = source.length > 150_000
		? await writeModuleFiles(document.toJS() as RequirementSection, join(agentDir, "modules"))
		: undefined;
	return { index, contracts, modules: split?.directory, moduleFiles: split?.moduleFiles ?? [] };
}

type RequirementIndex = Awaited<ReturnType<typeof writeScenarioIndex>>;

function parseInput() {
	const { positionals, values } = parseArgs({
		allowPositionals: true,
		options: {
			"output-dir": { type: "string", short: "o" },
			"web-port": { type: "string" },
			port: { type: "string" },
			type: { type: "string" },
			"model-log": { type: "boolean" },
			"debug-model-io": { type: "boolean" },
			help: { type: "boolean", short: "h" },
		},
	});
	if (values.help) return;
	if (positionals.length > 1 || (values.type && values.type !== "web")) {
		throw new Error("Expected one web requirements path");
	}
	const input = positionals[0] ?? process.env.ARCBENCH_TASK_DIR;
	const output = values["output-dir"] ?? process.env.ARCBENCH_TEMPLATE_DIR;
	if (!input || !output) throw new Error("A requirements path and --output-dir are required");
	const port = Number(values["web-port"] ?? values.port ?? process.env.ARCBENCH_WEB_PORT ?? 3000);
	if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error("Invalid web port");
	return { input: resolve(input), output: resolve(output), port };
}

async function run() {
	const args = parseInput();
	if (!args) {
		console.log("Usage: node index.ts <requirement_path> --output-dir <dir> [--type web] [--web-port <port>]");
		return;
	}
	const requirements = (await stat(args.input)).isDirectory() ? join(args.input, "requirements.yaml") : args.input;
	await access(requirements);
	const separation = relative(dirname(requirements), args.output);
	if (!separation || (!isAbsolute(separation) && separation !== ".." && !separation.startsWith(`..${sep}`))) {
		throw new Error("The output must be outside the requirements directory");
	}
	const baseUrl = process.env.OPENAI_BASE_URL;
	const apiKey = process.env.OPENAI_API_KEY;
	const modelId = process.env.MODEL ?? "deepseek-flash";
	const thinkingLevel = process.env.MODEL_REASONING ?? "low";
	if (thinkingLevel !== "off" && thinkingLevel !== "low" && thinkingLevel !== "high") {
		throw new Error("MODEL_REASONING must be off, low, or high");
	}
	if (!baseUrl || !apiKey) throw new Error("OPENAI_BASE_URL and OPENAI_API_KEY are required");
	const maxMinutes = Number(process.env.ARC_MAX_MINUTES ?? 180);
	const reviewRounds = Number(process.env.ARC_REVIEW_ROUNDS ?? 3);
	const maxTokens = Number(process.env.MAX_OUTPUT_TOKENS ?? 32768);
	const toolOutputChars = Number(process.env.ARC_TOOL_OUTPUT_CHARS ?? 8000);
	const cacheAffinity = (process.env.ARC_CACHE_AFFINITY ?? "1") !== "0";
	const tokenOptions = new Set(
		(process.env.ARC_TOKEN_OPTS ?? "")
			.split(",")
			.map((name) => name.trim())
			.filter(Boolean),
	);
	for (const name of tokenOptions) {
		if (!(tokenOptionNames as readonly string[]).includes(name)) throw new Error(`Unknown ARC_TOKEN_OPTS entry: ${name}`);
	}
	const tokenGuides = tokenOptions as Set<TokenOption>;
	console.log(`[pi] Reasoning ${thinkingLevel}; token options: output=${toolOutputChars} affinity=${cacheAffinity} opts=${[...tokenOptions].join("+") || "none"}`);
	if (tokenGuides.has("quiet")) {
		Object.assign(process.env, {
			NPM_CONFIG_LOGLEVEL: "error",
			NPM_CONFIG_FUND: "false",
			NPM_CONFIG_AUDIT: "false",
			NPM_CONFIG_UPDATE_NOTIFIER: "false",
			NPM_CONFIG_PROGRESS: "false",
			NO_COLOR: "1",
			FORCE_COLOR: "0",
		});
	}
	if (!Number.isFinite(maxMinutes) || maxMinutes <= 0 || maxMinutes > 480) throw new Error("Invalid ARC_MAX_MINUTES");
	if (!Number.isInteger(reviewRounds) || reviewRounds < 1) throw new Error("Invalid ARC_REVIEW_ROUNDS");
	if (!Number.isInteger(maxTokens) || maxTokens <= 0) throw new Error("Invalid MAX_OUTPUT_TOKENS");
	if (!Number.isInteger(toolOutputChars) || (toolOutputChars !== 0 && toolOutputChars < 2000)) {
		throw new Error("ARC_TOOL_OUTPUT_CHARS must be 0 or at least 2000");
	}
	const deepseek = modelId.toLowerCase().includes("deepseek") || new URL(baseUrl).hostname === "api.deepseek.com";
	const agentDir = await mkdtemp(join(tmpdir(), "pi-arcbench-"));
	await mkdir(args.output, { recursive: true });
	try {
		const scenarioIndex = await writeScenarioIndex(requirements, agentDir);
		const modelRuntime = await ModelRuntime.create({ authPath: join(agentDir, "auth.json"), modelsPath: null });
		modelRuntime.registerProvider(provider, {
			baseUrl,
			api: "openai-completions",
			apiKey,
			models: [
				{
					id: modelId,
					name: modelId,
					input: ["text"],
					reasoning: deepseek,
					cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
					contextWindow: 131072,
					maxTokens,
					compat: deepseek
						? {
								thinkingFormat: "deepseek",
								maxTokensField: "max_tokens",
								supportsStore: false,
								supportsReasoningEffort: modelId === "deepseek-flash",
								requiresReasoningContentOnAssistantMessages: true,
								...(cacheAffinity
									? { promptCacheKeyMode: "enabled" as const, sendSessionAffinityHeaders: true, sessionAffinityFormat: "openai" as const }
									: {}),
							}
						: undefined,
				},
			],
		});
		const model = modelRuntime.getModel(provider, modelId);
		if (!model) throw new Error(`Pi could not load model ${modelId}`);
		const settingsManager = SettingsManager.inMemory(
			tokenGuides.has("compact")
				? { compaction: { enabled: true, reserveTokens: 131072 - 64000, keepRecentTokens: 12000 } }
				: undefined,
		);
		const toolOutputDir = join(agentDir, "tool-output");
		await mkdir(toolOutputDir, { recursive: true });
		const toolOutputStats = { truncated: 0, droppedChars: 0 };
		const resourceLoader = new DefaultResourceLoader({
			cwd: args.output,
			agentDir,
			settingsManager,
			noContextFiles: true,
			noExtensions: true,
			extensionFactories:
				toolOutputChars > 0
					? [{ name: "arc-tool-output", factory: (pi) => limitBashOutput(pi, toolOutputChars, toolOutputDir, toolOutputStats) }]
					: [],
			noSkills: true,
			noPromptTemplates: true,
			noThemes: true,
		});
		await resourceLoader.reload();
		const sessions: { session: Awaited<ReturnType<typeof createAgentSession>>["session"]; dispose: () => void }[] = [];
		const openSession = async (label = "") => {
			const { session } = await createAgentSession({
				cwd: args.output,
				agentDir,
				modelRuntime,
				model,
				thinkingLevel,
				settingsManager,
				resourceLoader,
				sessionManager: SessionManager.inMemory(args.output),
			});
			const prefix = label ? `[pi:${label}]` : "[pi]";
			const unsubscribe = session.subscribe((event) => {
				if (event.type === "tool_execution_start") console.log(`${prefix} ${event.toolName}`);
				if (event.type === "message_end" && event.message.role === "assistant") {
					const { usage, stopReason } = event.message;
					console.log(`${prefix} ${stopReason} / input=${usage.input} cache=${usage.cacheRead} output=${usage.output}`);
					if (stopReason === "error") console.log(`${prefix} provider error: ${String(event.message.errorMessage ?? "").slice(0, 300)}`);
				}
			});
			const handle = {
				session,
				dispose: () => {
					unsubscribe();
					session.dispose();
				},
			};
			sessions.push(handle);
			return handle;
		};
		const totals = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0, toolCalls: 0, assistantMessages: 0 };
		const addStats = (session: Awaited<ReturnType<typeof createAgentSession>>["session"]) => {
			const { tokens, toolCalls, assistantMessages } = session.getSessionStats();
			totals.input += tokens.input;
			totals.output += tokens.output;
			totals.cacheRead += tokens.cacheRead;
			totals.cacheWrite += tokens.cacheWrite;
			totals.total += tokens.total;
			totals.toolCalls += toolCalls;
			totals.assistantMessages += assistantMessages;
		};
		const startedAt = performance.now();
		const budgetMs = Math.max(120_000, maxMinutes * 60_000 - startedAt - platformReserveMs);
		const deadline = startedAt + budgetMs;
		let expired = false;
		const timer = setTimeout(() => {
			expired = true;
			for (const { session } of sessions) void session.abort();
		}, budgetMs);
		const workerLimit = Number(process.env.PI_ARCBENCH_WORKERS ?? 4);
		const parallel =
			process.env.PI_ARCBENCH_PARALLEL === "1" && workerLimit >= 2 && (scenarioIndex?.moduleFiles.length ?? 0) >= 2;
		try {
			if (parallel && scenarioIndex) {
				await runParallel({
					requirements,
					port: args.port,
					output: args.output,
					scenarioIndex,
					workerLimit,
					startedAt,
					deadline,
					isExpired: () => expired,
					openSession,
					addStats,
				});
			} else {
				const { session } = await openSession();
				let generationExpired = false;
				const generationTimer = setTimeout(
					() => {
						generationExpired = true;
						void session.abort();
					},
					Math.max(budgetMs / 2, budgetMs - minimumReviewMs),
				);
				try {
					console.log("[pi] Implementing application");
					await runStage(
						session,
						withTokenGuides(makePrompt(requirements, args.port, scenarioIndex), tokenGuides, "implement"),
						() => expired || generationExpired,
					);
				} finally {
					clearTimeout(generationTimer);
				}
				if (generationExpired) console.log("[pi] Safety cap reached during implementation; reserving time for verification.");
				else console.log(`[pi] Implementation finished after ${Math.round((performance.now() - startedAt) / 60_000)} min`);
				console.log(session.getLastAssistantText() ?? "");
				for (let round = 1; round <= reviewRounds && !expired; round++) {
					const before = await sourceFingerprint(args.output);
					console.log(`[pi] Verifying application (round ${round}/${reviewRounds})`);
					const findings = await structureFindings(args.output);
					console.log(`[pi] Structure scan: ${findings.length} file(s) flagged`);
					try {
						await runStage(
							session,
							withStructureFindings(
								withTokenGuides(makeReviewPrompt(requirements, args.port, scenarioIndex), tokenGuides, "review"),
								findings,
							),
							() => expired,
						);
					} catch (error) {
						console.warn("[pi] Browser review stopped:", error instanceof Error ? error.message : String(error));
						break;
					}
					const after = await sourceFingerprint(args.output);
					if (after === before) {
						console.log(`[pi] Review round ${round} changed no source files; stopping.`);
						break;
					}
					console.log(`[pi] Review round ${round} changed source files.`);
				}
				if (expired) console.log("[pi] Safety cap reached. Checking the generated output.");
				console.log(session.getLastAssistantText() ?? "");
				addStats(session);
			}
			const { toolCalls, assistantMessages, ...tokens } = totals;
			console.log(`[pi] Tool output limit: ${toolOutputStats.truncated} bash results shortened, ${toolOutputStats.droppedChars} chars kept out of context`);
			console.log(JSON.stringify({ model: modelId, tokens, toolCalls, assistantMessages, parallel }));
			await Promise.all(outputFiles.map((file) => access(join(args.output, file))));
		} finally {
			clearTimeout(timer);
			for (const handle of sessions) handle.dispose();
		}
	} finally {
		await stopLeftoverProcesses(args.output, args.port);
		await rm(agentDir, { recursive: true, force: true });
	}
}

const platformReserveMs = 45_000;
const minimumReviewMs = 15 * 60_000;
const ignoredDirectories = new Set(["node_modules", "dist", "build", ".git", ".vite", "coverage", "test-results"]);
const ignoredExtensions = /\.(?:db|sqlite3?|db-journal|db-wal|db-shm|log)$/i;

async function sourceFingerprint(root: string): Promise<string> {
	const entries: string[] = [];
	async function walk(directory: string) {
		for (const entry of await readdir(directory, { withFileTypes: true })) {
			const path = join(directory, entry.name);
			if (entry.isDirectory()) {
				if (!ignoredDirectories.has(entry.name)) await walk(path);
			} else if (entry.isFile() && !ignoredExtensions.test(entry.name)) {
				const info = await stat(path);
				entries.push(`${relative(root, path)}:${info.size}:${info.mtimeMs}`);
			}
		}
	}
	await walk(root);
	return entries.sort().join("\n");
}

type Session = Awaited<ReturnType<typeof createAgentSession>>["session"];

interface ParallelOptions {
	requirements: string;
	port: number;
	output: string;
	scenarioIndex: NonNullable<RequirementIndex>;
	workerLimit: number;
	startedAt: number;
	deadline: number;
	isExpired: () => boolean;
	openSession: (label?: string) => Promise<{ session: Session; dispose: () => void }>;
	addStats: (session: Session) => void;
}

function partitionModules(modules: ModuleFile[], count: number) {
	const bins = Array.from({ length: count }, () => ({ bytes: 0, modules: [] as ModuleFile[] }));
	for (const module of [...modules].sort((first, second) => second.bytes - first.bytes)) {
		const bin = bins.reduce((smallest, candidate) => (candidate.bytes < smallest.bytes ? candidate : smallest));
		bin.modules.push(module);
		bin.bytes += module.bytes;
	}
	return bins
		.filter((bin) => bin.modules.length)
		.map((bin) => bin.modules.sort((first, second) => first.slug.localeCompare(second.slug, undefined, { numeric: true })));
}

async function runTimed(session: Session, prompt: string, until: number, isExpired: () => boolean, label: string) {
	let stageExpired = false;
	const remaining = until - performance.now();
	if (remaining <= 5_000 || isExpired()) return;
	const stageTimer = setTimeout(() => {
		stageExpired = true;
		void session.abort();
	}, remaining);
	try {
		await runStage(session, prompt, () => isExpired() || stageExpired);
	} catch (error) {
		console.warn(`[pi:${label}] stopped:`, error instanceof Error ? error.message : String(error));
	} finally {
		clearTimeout(stageTimer);
	}
	if (stageExpired) console.log(`[pi:${label}] reached its stage budget`);
}

async function runParallel(options: ParallelOptions) {
	const { requirements, port, output, scenarioIndex, isExpired, openSession, addStats, startedAt, deadline } = options;
	const total = deadline - startedAt;
	const foundationEnd = startedAt + total * 0.22;
	const workersEnd = startedAt + total * 0.8;
	const groups = partitionModules(scenarioIndex.moduleFiles, Math.min(options.workerLimit, scenarioIndex.moduleFiles.length));
	const plan = join(output, "notes", "PLAN.md");
	await mkdir(join(output, "notes"), { recursive: true });
	const assignment = groups
		.map((group, index) => `- worker-${index + 1}: ${group.map((module) => `${module.slug} (${module.title})`).join(", ")}`)
		.join("\n");
	console.log(`[pi] Parallel generation with ${groups.length} workers\n${assignment}`);

	const foundation = await openSession("foundation");
	console.log("[pi] Building shared foundation");
	await runTimed(
		foundation.session,
		makeFoundationPrompt(requirements, port, scenarioIndex, assignment, plan),
		foundationEnd,
		isExpired,
		"foundation",
	);
	console.log(foundation.session.getLastAssistantText() ?? "");
	addStats(foundation.session);
	foundation.dispose();
	if (isExpired()) return;

	console.log(`[pi] Starting ${groups.length} module workers`);
	await Promise.all(
		groups.map(async (group, index) => {
			const label = `worker-${index + 1}`;
			const worker = await openSession(label);
			await runTimed(
				worker.session,
				makeWorkerPrompt(requirements, scenarioIndex, group, groups.length, label, plan, 4100 + index),
				workersEnd,
				isExpired,
				label,
			);
			const remaining = workersEnd - performance.now();
			if (remaining > 120_000 && !isExpired()) {
				await runTimed(
					worker.session,
					`About ${Math.floor(remaining / 1000)} seconds remain for your assignment. Re-read the scenario titles of your modules and implement any scenario that is still missing or only partly working, then recheck your module compiles. Keep the same file ownership rules.`,
					workersEnd,
					isExpired,
					label,
				);
			}
			addStats(worker.session);
			worker.dispose();
		}),
	);
	if (isExpired()) return;

	const review = await openSession("review");
	const remainingSeconds = Math.max(0, Math.floor((deadline - performance.now()) / 1000));
	console.log(`[pi] Integrating and verifying application (${remainingSeconds}s remaining)`);
	await runTimed(
		review.session,
		`Several developers implemented this application in parallel: a shared foundation first, then one worker per group of requirement modules. Their plan is at ${JSON.stringify(plan)} and their notes are in ${JSON.stringify(join(output, "notes"))}. About ${remainingSeconds} seconds remain. First install dependencies if needed, run the frontend production build and start the backend on a port other than ${port}, and fix any build, import, route-registration or startup error, because a broken build fails every scenario. Then make sure the shared navigation reaches every module's screens.\n\n${makeReviewPrompt(requirements, port, scenarioIndex)}`,
		deadline,
		isExpired,
		"review",
	);
	console.log(review.session.getLastAssistantText() ?? "");
	addStats(review.session);
}

function makeFoundationPrompt(
	requirements: string,
	port: number,
	scenarioIndex: NonNullable<RequirementIndex>,
	assignment: string,
	plan: string,
): string {
	return `You are the lead developer of a team that will build a complete web application in the current directory from the requirement document at ${JSON.stringify(requirements)}. The requirements are split into module files at ${JSON.stringify(scenarioIndex.modules)}; read its README, overview.yaml and shared.md, then skim every module's requirement names and scenario Given steps. Use the scenario index at ${JSON.stringify(scenarioIndex.index)}.${scenarioIndex.contracts ? ` The explicit role and name index is at ${JSON.stringify(scenarioIndex.contracts)}.` : ""}

Your job in this turn is only the shared foundation. After you finish, these parallel workers will implement the modules at the same time, each in its own files:
${assignment}

The deployment installs dependencies and runs npm run build in frontend, then installs dependencies and runs npm run start in backend. Build the frontend into frontend/dist and have the backend serve it with fallback to index.html for client-side routes. Bind to 0.0.0.0 and read PORT with ${port} as the default. The evaluator uses a clean application startup.

Build this foundation, keeping it small and working:
1. frontend and backend package.json files, with every dependency the team will need installed now (run npm install in both). Workers must not add dependencies. Prefer React with Vite and React Router, and Express or node:http on the backend.
2. A module registry so workers never edit a shared router file. Each module slug (module-1, module-2, ...) owns frontend/src/modules/<slug>/ with an index file that exports its routes, and backend/modules/<slug>.js that exports a function receiving the app (or router) and the shared data helpers. Load all frontend modules automatically with import.meta.glob (eager) and all backend modules automatically at startup. Create a stub for every module slug so the build passes.
3. One shared data store seeded with every account, record and fixture that any scenario's Given steps require, across all modules, with the exact identities and values. Persist to a data file in a directory taken from a DATA_DIR environment variable, defaulting to a directory inside backend. Reseed from the initial fixtures on a clean start without an existing data file.
4. Shared authentication and session handling, the shared benchmark clock and date helpers if the requirements define a clock, and shared API helpers.
5. The shared layout: global navigation landmark, header, account menu and any named navigation the requirements place on every page, with the exact role names and link names. Link to the routes each module will own, so later screens are reachable from the start.
6. The home page and login flow, implemented fully.

Then run the production build, start the backend on a port other than ${port} to check that it serves the home page, and stop it in the same command. Finally write ${JSON.stringify(plan)} describing for the workers: the directory layout, how module registration works, the data store API and seed record identities, the auth and clock helpers, shared components and CSS conventions, the route paths reserved for each module, and how to check compilation (for example npx vite build --outDir /tmp/<slug>-dist from frontend). Keep each file write small enough to complete within the model output limit.`;
}

function makeWorkerPrompt(
	requirements: string,
	scenarioIndex: NonNullable<RequirementIndex>,
	group: ModuleFile[],
	workerCount: number,
	label: string,
	plan: string,
	smokePort: number,
): string {
	const browserHelper = fileURLToPath(new URL("./browser.mjs", import.meta.url));
	const owned = group
		.map((module) => `- ${module.slug}: ${module.title}, requirements in ${JSON.stringify(module.file)}; you own frontend/src/modules/${module.slug}/ and backend/modules/${module.slug}.js`)
		.join("\n");
	return `You are ${label}, one of ${workerCount} developers implementing a web application in the current directory in parallel. The full requirement document is ${JSON.stringify(requirements)}; its modules, overview.yaml and shared.md are in ${JSON.stringify(scenarioIndex.modules)}. The lead developer built the shared foundation and described it in ${JSON.stringify(plan)}. Read that plan, overview.yaml and shared.md first, then inspect the existing foundation code.

Your assignment is every requirement and every acceptance scenario in these modules:
${owned}

Implement actual application behavior for each scenario: exact labels, headings, seeded values, permissions, errors, confirmations, persistence across reload, and route constraints, with the specified roles and accessible names. A quoted control or region with an explicit role is a role-and-accessible-name contract inside the container the requirement states. Build a thin working version of every scenario in your modules before polishing any one of them.

Other developers are editing other modules at the same time. Put your code in the files you own. If you must change a shared file such as the layout, navigation, data store seeds or shared styles, re-read it immediately before editing and make one small targeted edit; never rewrite or reformat a shared file and never delete code you did not write. Do not edit another worker's module files. Do not run npm install or add dependencies, and do not write to frontend/dist. Check that your code compiles with an isolated build such as npx vite build --outDir /tmp/${label}-dist --emptyOutDir from frontend. To exercise the backend, run it on port ${smokePort} with DATA_DIR pointing at a fresh temporary directory, and stop it in the same command. A Chromium helper is available: import { launchBrowser } from ${JSON.stringify(browserHelper)} in a temporary .mjs script outside the project if you want to check a flow, using a build in your temporary outDir served by a backend copy only if that is quick. Keep each file write small enough to complete within the model output limit. When done, write notes/${label}.md listing the scenarios you implemented and any you could not finish.`;
}

async function stopLeftoverProcesses(output: string, port: number) {
	let entries: string[];
	try {
		entries = await readdir("/proc");
	} catch {
		return;
	}
	const root = await realpath(output).catch(() => resolve(output));
	const protectedPids = new Set<number>();
	for (let pid = process.pid; pid > 1 && !protectedPids.has(pid); ) {
		protectedPids.add(pid);
		const status = await readFile(`/proc/${pid}/stat`, "utf8").catch(() => "");
		pid = Number(status.slice(status.lastIndexOf(")") + 2).split(" ")[1]);
	}
	const inside = (path: string) => {
		const location = relative(root, path);
		return !location || (!location.startsWith("..") && !isAbsolute(location));
	};
	const listeningInodes = new Set<string>();
	for (const table of ["/proc/net/tcp", "/proc/net/tcp6"]) {
		const rows = (await readFile(table, "utf8").catch(() => "")).split("\n").slice(1);
		for (const row of rows) {
			const fields = row.trim().split(/\s+/);
			if (fields.length < 10 || fields[3] !== "0A") continue;
			if (Number.parseInt(fields[1].split(":").pop() ?? "", 16) === port) listeningInodes.add(fields[9]);
		}
	}
	const leftovers: number[] = [];
	for (const entry of entries) {
		const pid = Number(entry);
		if (!Number.isInteger(pid) || protectedPids.has(pid)) continue;
		const cwd = await realpath(`/proc/${pid}/cwd`).catch(() => "");
		let owned = Boolean(cwd && inside(cwd));
		if (!owned && listeningInodes.size) {
			const fds = await readdir(`/proc/${pid}/fd`).catch(() => [] as string[]);
			for (const fd of fds) {
				const target = await readlink(`/proc/${pid}/fd/${fd}`).catch(() => "");
				const inode = /^socket:\[(\d+)\]$/.exec(target)?.[1];
				if (inode && listeningInodes.has(inode)) {
					owned = true;
					break;
				}
			}
		}
		if (owned) leftovers.push(pid);
	}
	if (!leftovers.length) return;
	console.log(`[pi] Stopping ${leftovers.length} leftover process(es) before deployment`);
	for (const signal of ["SIGTERM", "SIGKILL"] as const) {
		for (const pid of leftovers) {
			try {
				process.kill(pid, signal);
			} catch {}
		}
		await delay(1_000);
	}
}

function makePrompt(requirements: string, port: number, scenarioIndex: RequirementIndex): string {
	const coverage = scenarioIndex
		? ` Use the scenario index at ${JSON.stringify(scenarioIndex.index)} to track coverage. Work through the entire index. Allocate time to every top-level module and note any implementation gaps for review.`
		: "";
	const contracts = scenarioIndex?.contracts
		? ` Use the explicit role and name index at ${JSON.stringify(scenarioIndex.contracts)} as a consistency check. The referenced requirements specify the container, screen and state where each element must appear.`
		: "";
	const reading = scenarioIndex?.modules
		? ` The full requirements are also organized into module files at ${JSON.stringify(scenarioIndex.modules)}. Read the README, overview and shared requirements first, then read and implement one module at a time. For very large Practice requirements, finish a thin working implementation for every module and every scenario family before spending time on browser review or visual polish. Establish shared authentication, account navigation, search, passenger or profile records, orders or saved records, payment or confirmation state, and reload persistence before polishing isolated screens. Keep every cross-module route and state transition reachable from a clean start. Each shared reference carries the same requirement wherever it appears. Consult the original YAML for source line references and resolve assets relative to it.`
		: " Read the document in full, including all acceptance scenarios.";
	return `Build a complete web application in the current directory from the requirement document at ${JSON.stringify(requirements)}.${reading}${coverage}${contracts} Use reference assets from the same input directory when applicable.

The deployment installs dependencies and runs npm run build in frontend, then installs dependencies and runs npm run start in backend. Provide both package.json files. Build the frontend into frontend/dist and have the backend serve it, including navigation to client-side routes. Bind to 0.0.0.0 and read PORT with ${port} as the default. Include every required seed value and persistence behavior. The evaluator uses a clean application startup.

For date-sensitive flows, identify which dates come from fixture records, which are set by an explicit benchmark clock, and which are relative to the runtime date. Use the specified source for each rule. Share that date logic across the calendar, date validation, search, results and downstream records. When a calendar spans months, expose reachable previous and next month controls and uniquely named dates in each displayed month.

Keep the native role of navigation links and action buttons inside menus and other named containers unless the requirements explicitly assign a different role. Use anchors for destinations in site or account navigation. Use buttons for workflow commands such as creating, editing, opening a record's details from its action area, and canceling a form, even when the command transitions to a new screen. Verify the control's computed role and accessible name within the container where the user activates it.

Implement and verify the entry flows that downstream scenarios share first. Before adding long-tail screens, prove the shared homepage, authentication, search, account navigation, and primary list/detail flows on a clean reload. Keep those routes and their seeded records available after every later edit. For multi-step scenarios, implement the complete state transition chain with persistent storage before styling or optional copy. Provide a clearly named Home link in the main navigation to return to the application's entry page. Use a semantic navigation landmark for global navigation, with the exact name required by the application. Keep actions in the ancestor scopes stated in the requirements, including menus, nested navigation, named feeds, panels, and dialogs. Keep submenu destinations keyboard-accessible and check the full path from the parent control to the destination. Give each named area its required accessible name and make business records inspectable in that area. Make every named area the innermost titled container for its content: render it as <section aria-label="Name"> with a heading of the same name, or as a native form, fieldset, dialog, list, or table with that name. Do not wrap a whole page, a page body, or several named areas in section, article, form, fieldset, or details; use div or main for page-level wrappers, and never give an outer container a heading that repeats a nested area's name. Render each business record as one list item or table row with no nested list items inside it. Preserve declared distinctions between a login identifier, display name and business record, and reconcile identities and initial data using the exact scenario prerequisites. For each named interaction, provide a single identifiable action within its specified scope. When an image and its text both open the same item, use one linked control around them or leave one decorative. Keep genuinely distinct actions accessible. Verify keyboard navigation as well as pointer navigation wherever specified.

Implement actual application behavior for every scenario in the requirement document. Treat every scenario as in-scope, including long-tail error, persistence, keyboard, alternate-identity, and deep-route cases. Do not describe a scenario as unverified or out of scope unless the requirement itself explicitly excludes it. Use native controls, clear visible labels, semantic landmarks and accessible names as specified. For text inputs, include the specified field text as both an associated label and a matching placeholder when appropriate. A quoted control or region with an explicit role is a role-and-accessible-name contract. Confirm that the computed name is present even for landmarks, regions, and live status announcements where visible text alone may not supply one. For each flow, carry the state across navigation and ensure that save, cancel, confirm, and reload leave users on the specified screen with the specified data. Give named destination screens a visible heading that identifies the screen. Read every scenario's exact labels, seeded values, permissions, error, confirmation, persistence, and route constraints from the requirement document. Build a complete thin implementation of all scenario paths before polishing any one path. Use simple shared state so every named flow is reachable and performs its state changes. Create both package.json files and a minimal working frontend and backend immediately, then extend the application incrementally. Keep each file write and edit small enough to complete within the model output limit. Never emit a whole large application in a single tool call. Produce a working build first. A Chromium helper will be available in the next prompt for browser verification, so use the current turn to implement the application and check its build and startup.`;
}

function makeReviewPrompt(requirements: string, port: number, scenarioIndex: RequirementIndex): string {
	const browserHelper = fileURLToPath(new URL("./browser.mjs", import.meta.url));
	const coverage = scenarioIndex
		? ` Use the scenario index at ${JSON.stringify(scenarioIndex.index)} to select smoke checks across the top-level modules. Start with the repeated scenario starting conditions when present and consult the full Given steps at their source lines for seed data and setup details. Retest those paths from the initial page, using the exact named links and landmark scopes from Given and When, including navigation through parent menus and opening destinations after authentication.`
		: "";
	const contracts = scenarioIndex?.contracts
		? ` Use the explicit role and name index at ${JSON.stringify(scenarioIndex.contracts)} while checking these paths.`
		: "";
	const modules = scenarioIndex?.modules
		? ` Read individual modules and their shared requirements at ${JSON.stringify(scenarioIndex.modules)} as needed.`
		: "";
	return `Now verify and improve the application you built. Read the scenarios in ${JSON.stringify(requirements)} again against the running production build.${coverage}${contracts}${modules} First complete any interrupted file writes and make sure the application builds and starts. Start the backend on a free smoke-test port other than ${port}, with temporary data if it persists state. Derive concise smoke checks from the requirements, fix failures in the application, then run the checks again.

Use your bash and write tools to create a temporary .mjs script. Import { launchBrowser } from ${JSON.stringify(browserHelper)}, await launchBrowser(), then use browser.newPage() and page.goto(). For each scenario under review, take the expected outcomes and selectors from the requirement before inspecting the implementation. Check explicit role-and-name pairs with getByRole(role, { name, exact: true }), including dynamic statuses and named regions, and use label or text locators where the requirement specifies those. Check expectations with node:assert/strict and use browser.close() in a finally block. Group related interactions so each script tests a complete flow. Use fresh data or a fresh browser context when the requirements call for a clean state. Capture current URL, visible headings, input values, and rendered accessibility structure for failures. Validate destination identity, the expected data or its absence, persisted changes, and visible feedback after actions. Fix the application if you find mismatches and rerun the affected flows.

Start review with the flows that other scenarios depend on. Before opening the implementation, scan the Given steps across modules and list reused prerequisites with their required starting page, identity, actions and first destination assertion. In a fresh browser context, replay the highest reuse paths from the published entry point. Use the specified credentials and check the exact post-login destination and named landmark before continuing. Exercise any shared record discovery and creation path through its actual controls, then confirm that a later screen can find and use the resulting record. A prerequisite failure takes priority over feature-specific checks. After fixing it, rerun both the prerequisite and a dependent flow from a fresh context.

Check that each named action resolves to one element in its required scope before activating it. Check that every named area resolves to exactly one element and that no ancestor section, article, form, fieldset, or details contains the same heading text; replace page-level section wrappers with div. When a scenario describes an individually named record, verify the accessible name on the actual row, list item, or group and find its actions within that record. Render displayed field values in their own elements so a value can be read independently of its label. For an editable public identity, verify the saved display name within the public profile, then sign in from a second fresh browser context and repeat the check there. Verify that form errors appear within the specified region and are announced when they occur. Add focused coverage for alternate paths after proving the shared entry paths. Leave the generated application ready for a clean startup and keep temporary verification files out of the delivery directory. Summarize the verified and unverified flows.`;
}

run().catch((error: unknown) => {
	console.error(error instanceof Error ? error.message : String(error));
	process.exitCode = 1;
});
