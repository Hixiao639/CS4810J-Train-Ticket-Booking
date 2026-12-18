import { access, mkdir, mkdtemp, rm, stat } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import {
	createAgentSession,
	DefaultResourceLoader,
	ModelRuntime,
	SessionManager,
	SettingsManager,
} from "@earendil-works/pi-coding-agent";

const provider = "benchmark";
const outputFiles = ["frontend/package.json", "backend/package.json"];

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
	if (!baseUrl || !apiKey) throw new Error("OPENAI_BASE_URL and OPENAI_API_KEY are required");
	const maxMinutes = Number(process.env.ARC_MAX_MINUTES ?? 25);
	const maxTokens = Number(process.env.MAX_OUTPUT_TOKENS ?? 24576);
	if (!Number.isFinite(maxMinutes) || maxMinutes <= 0 || maxMinutes > 120) throw new Error("Invalid ARC_MAX_MINUTES");
	if (!Number.isInteger(maxTokens) || maxTokens <= 0) throw new Error("Invalid MAX_OUTPUT_TOKENS");
	const deepseek = modelId.toLowerCase().includes("deepseek") || new URL(baseUrl).hostname === "api.deepseek.com";
	const agentDir = await mkdtemp(join(tmpdir(), "pi-arcbench-"));
	await mkdir(args.output, { recursive: true });
	try {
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
								supportsReasoningEffort: false,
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
			thinkingLevel: process.env.MODEL_REASONING === "off" ? "off" : "low",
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
		const timer = setTimeout(() => {
			expired = true;
			void session.abort();
		}, maxMinutes * 60_000);
		try {
			const checks = join(agentDir, "check-workflows.mjs");
			await session.prompt(makeAcceptancePrompt(requirements, checks));
			if (expired) throw new Error("Pi reached its time budget while drafting acceptance checks");
			await session.prompt(makePrompt(requirements, args.port));
			if (expired) {
				console.log("[pi] Generation reached the time budget. Checking the generated output.");
				await Promise.all(outputFiles.map((file) => access(join(args.output, file))));
				return;
			}
			const lastMessage = session.messages.findLast((message) => message.role === "assistant");
			if (lastMessage?.stopReason === "error") throw new Error(lastMessage.errorMessage ?? "Pi provider error");
			console.log(session.getLastAssistantText() ?? "");
			await session.prompt(makeReviewPrompt(requirements, args.port, checks));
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

function makeAcceptancePrompt(requirements: string, checks: string): string {
	const browserHelper = fileURLToPath(new URL("./browser.mjs", import.meta.url));
	return `Read the requirements at ${JSON.stringify(requirements)} before implementing anything. Write a runnable Node.js smoke-test script outside the delivery directory at ${JSON.stringify(checks)}. Import launchBrowser from ${JSON.stringify(browserHelper)}, take the application URL as the first command-line argument, and close the browser in a finally block. Only write the test script in this turn. Keep it concise and write it in small, complete increments. Do not attempt to emit the entire script in one tool call. Limit this initial draft to a few critical shared workflows so implementation begins promptly.

Derive checks from the published scenarios. Prioritize common entry workflows that unlock later scenarios, then add independent coverage for other core paths. For each path, assert outcomes using the exact user-visible values from the requirements. Scope actions to the named parent screen, menu, navigation or region when the scenario specifies one, and check destination state as well as whether an action can be clicked. Use a fresh browser context for each path. Print one result per path and continue on a failure so later checks still run. Avoid assumptions about implementation, internal APIs, or the framework. If a browser check cannot be derived from the specification alone, leave that case unverified.`;
}

function makePrompt(requirements: string, port: number): string {
	return `Build a complete web application in the current directory from the requirement document at ${JSON.stringify(requirements)}. Read it in full, including all acceptance scenarios. Use reference assets from the same input directory when applicable.

The deployment installs dependencies and runs npm run build in frontend, then installs dependencies and runs npm run start in backend. Provide both package.json files. Build the frontend into frontend/dist and have the backend serve it, including navigation to client-side routes. Bind to 0.0.0.0 and read PORT with ${port} as the default. Include every required seed value and persistence behavior. The evaluator uses a clean application startup.

Implement and verify the entry flows that downstream scenarios share first. Preserve declared distinctions between a login identifier, display name and business record, and reconcile identities and initial data using the exact scenario prerequisites. For each named interaction, provide a single identifiable action within its specified scope. When an image and its text both open the same item, use one linked control around them or leave one decorative. Keep genuinely distinct actions accessible. Verify keyboard navigation as well as pointer navigation wherever specified.

Implement actual application behavior for the scenarios. Use native controls, clear visible labels, semantic landmarks and accessible names as specified. A quoted control or region with an explicit role is a role-and-accessible-name contract. Confirm that the computed name is present even for landmarks, regions, and live status announcements where visible text alone may not supply one. For each flow, carry the state across navigation and ensure that save, cancel, confirm, and reload leave users on the specified screen with the specified data. Give named destination screens a visible heading that identifies the screen. Read any explicit timing, locale, data, and route constraints from the requirement document. Create both package.json files and a minimal working frontend and backend immediately, then extend the application incrementally. Keep each file write and edit small enough to complete within the model output limit. Never emit a whole large application in a single tool call. Produce a working build first. A Chromium helper will be available in the next prompt for browser verification, so use the current turn to implement the application and check its build and startup.`;
}

function makeReviewPrompt(requirements: string, port: number, checks: string): string {
	const browserHelper = fileURLToPath(new URL("./browser.mjs", import.meta.url));
	return `Now verify and improve the application you built. Read the scenarios in ${JSON.stringify(requirements)} again against the running production build. Start the backend on a free smoke-test port other than ${port}, with temporary data if it persists state. Run the smoke checks you drafted before implementation at ${JSON.stringify(checks)}, passing that app URL. Keep their original expectations unless the requirement itself calls for a correction. Fix failures in the application, then run the checks again.

Use your bash and write tools to create a temporary .mjs script. Import { launchBrowser } from ${JSON.stringify(browserHelper)}, await launchBrowser(), then use browser.newPage() and page.goto(). For each scenario under review, take the expected outcomes and selectors from the requirement before inspecting the implementation. Check explicit role-and-name pairs with getByRole(role, { name, exact: true }), including dynamic statuses and named regions, and use label or text locators where the requirement specifies those. Check expectations with node:assert/strict and use browser.close() in a finally block. Group related interactions so each script tests a complete flow. Use fresh data or a fresh browser context when the requirements call for a clean state. Capture current URL, visible headings, input values, and rendered accessibility structure for failures. Validate destination identity, the expected data or its absence, persisted changes, and visible feedback after actions. Fix the application if you find mismatches and rerun the affected flows.

Start review with the flows that other scenarios depend on. Use the published user-facing actions and declared input values to establish each prerequisite from a clean state. Check that each named action resolves to one element in its required scope before activating it. Add focused coverage for alternate paths after proving the shared entry paths. Leave the generated application ready for a clean startup and keep temporary verification files out of the delivery directory. Summarize the verified and unverified flows.`;
}

run().catch((error: unknown) => {
	console.error(error instanceof Error ? error.message : String(error));
	process.exitCode = 1;
});
