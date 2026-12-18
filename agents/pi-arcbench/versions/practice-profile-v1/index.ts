import { access, mkdir, mkdtemp, readFile, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import {
	createAgentSession,
	DefaultResourceLoader,
	ModelRuntime,
	SessionManager,
	SettingsManager,
} from "@earendil-works/pi-coding-agent";
import { LineCounter, isMap, isScalar, isSeq, parseDocument, stringify } from "yaml";

const provider = "benchmark";
const outputFiles = ["frontend/package.json", "backend/package.json"];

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
	const modules = await Promise.all(children.map(async (section, i) => {
		const file = `module-${i + 1}.yaml`;
		await writeFile(join(directory, file), stringify(section, yamlOptions));
		return `- ${file} — ${section.id} ${section.name}`;
	}));
	await writeFile(join(directory, "README.md"), ["Read overview.yaml and shared.md first.", "", ...modules].join("\n") + "\n");
	return directory;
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
		if (retries === 2 || !error.includes("model_proxy_error") || !/\b(?:EOF|ECONNRESET)\b/i.test(error)) {
			throw new Error(error);
		}
		console.log(`[pi] Retrying after upstream connection interruption (${retries + 1}/2)`);
		await delay(1000 * (retries + 1));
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
	const modules = source.length > 150_000
		? await writeModuleFiles(document.toJS() as RequirementSection, join(agentDir, "modules"))
		: undefined;
	return { index, contracts, modules };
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
	const maxMinutes = Number(process.env.ARC_MAX_MINUTES ?? 30);
	const maxTokens = Number(process.env.MAX_OUTPUT_TOKENS ?? 32768);
	if (!Number.isFinite(maxMinutes) || maxMinutes <= 0 || maxMinutes > 120) throw new Error("Invalid ARC_MAX_MINUTES");
	if (!Number.isInteger(maxTokens) || maxTokens <= 0) throw new Error("Invalid MAX_OUTPUT_TOKENS");
	const deepseek = modelId.toLowerCase().includes("deepseek") || new URL(baseUrl).hostname === "api.deepseek.com";
	const agentDir = await mkdtemp(join(tmpdir(), "pi-arcbench-"));
	await mkdir(args.output, { recursive: true });
	try {
		const scenarioIndex = await writeScenarioIndex(requirements, agentDir);
		const requirementBytes = (await stat(requirements)).size;
		const implementationFraction = requirementBytes > 300_000 ? 0.98 : requirementBytes > 150_000 ? 0.9 : 0.8;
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
							}
						: undefined,
				},
			],
		});
		const model = modelRuntime.getModel(provider, modelId);
		if (!model) throw new Error(`Pi could not load model ${modelId}`);
		const settingsManager = SettingsManager.inMemory();
		const resourceLoader = new DefaultResourceLoader({
			cwd: args.output,
			agentDir,
			settingsManager,
			noContextFiles: true,
			noExtensions: true,
			noSkills: true,
			noPromptTemplates: true,
			noThemes: true,
		});
		await resourceLoader.reload();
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
		const unsubscribe = session.subscribe((event) => {
			if (event.type === "tool_execution_start") console.log(`[pi] ${event.toolName}`);
			if (event.type === "message_end" && event.message.role === "assistant") {
				const { usage, stopReason } = event.message;
				console.log(`[pi] ${stopReason} / input=${usage.input} cache=${usage.cacheRead} output=${usage.output}`);
			}
		});
		let expired = false;
		let generationExpired = false;
		const timer = setTimeout(() => {
			expired = true;
			void session.abort();
		}, maxMinutes * 60_000);
		try {
			const generationTimer = setTimeout(() => {
				generationExpired = true;
				void session.abort();
			}, maxMinutes * 60_000 * implementationFraction);
			try {
				console.log("[pi] Implementing application");
				await runStage(session, makePrompt(requirements, args.port, scenarioIndex), () => expired || generationExpired);
			} finally {
				clearTimeout(generationTimer);
			}
			if (expired) {
				console.log("[pi] Generation reached the time budget. Checking the generated output.");
				await Promise.all(outputFiles.map((file) => access(join(args.output, file))));
				return;
			}
			if (generationExpired) console.log("[pi] Generation budget reached; reserving time for verification.");
			console.log(session.getLastAssistantText() ?? "");
			console.log("[pi] Verifying application");
			try {
				await runStage(session, makeReviewPrompt(requirements, args.port, scenarioIndex), () => expired);
			} catch (error) {
				console.warn("[pi] Browser review stopped:", error instanceof Error ? error.message : String(error));
			}
			if (expired) console.log("[pi] Review reached the time budget. Checking the generated output.");
			console.log(session.getLastAssistantText() ?? "");
			const { tokens, toolCalls, assistantMessages } = session.getSessionStats();
			console.log(JSON.stringify({ model: modelId, tokens, toolCalls, assistantMessages }));
			await Promise.all(outputFiles.map((file) => access(join(args.output, file))));
		} finally {
			clearTimeout(timer);
			unsubscribe();
			session.dispose();
		}
	} finally {
		await rm(agentDir, { recursive: true, force: true });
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

Implement and verify the entry flows that downstream scenarios share first. Before adding long-tail screens, prove the shared homepage, authentication, search, account navigation, and primary list/detail flows on a clean reload. Keep those routes and their seeded records available after every later edit. For multi-step scenarios, implement the complete state transition chain with persistent storage before styling or optional copy. Provide a clearly named Home link in the main navigation to return to the application's entry page. Use a semantic navigation landmark for global navigation, with the exact name required by the application. Keep actions in the ancestor scopes stated in the requirements, including menus, nested navigation, named feeds, panels, and dialogs. Keep submenu destinations keyboard-accessible and check the full path from the parent control to the destination. Give each named area its required accessible name and make business records inspectable in that area. Preserve declared distinctions between a login identifier, display name and business record, and reconcile identities and initial data using the exact scenario prerequisites. For each named interaction, provide a single identifiable action within its specified scope. When an image and its text both open the same item, use one linked control around them or leave one decorative. Keep genuinely distinct actions accessible. Verify keyboard navigation as well as pointer navigation wherever specified.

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

Check that each named action resolves to one element in its required scope before activating it. When a scenario describes an individually named record, verify the accessible name on the actual row, list item, or group and find its actions within that record. Render displayed field values in their own elements so a value can be read independently of its label. For an editable public identity, verify the saved display name within the public profile, then sign in from a second fresh browser context and repeat the check there. Verify that form errors appear within the specified region and are announced when they occur. Add focused coverage for alternate paths after proving the shared entry paths. Leave the generated application ready for a clean startup and keep temporary verification files out of the delivery directory. Summarize the verified and unverified flows.`;
}

run().catch((error: unknown) => {
	console.error(error instanceof Error ? error.message : String(error));
	process.exitCode = 1;
});
