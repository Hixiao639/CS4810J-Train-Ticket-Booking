import { access, mkdir, mkdtemp, rm, stat } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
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
			await session.prompt(makePrompt(requirements, args.port));
			if (expired) throw new Error("Pi generation reached its time budget");
			const lastMessage = session.messages.findLast((message) => message.role === "assistant");
			if (lastMessage?.stopReason === "error") throw new Error(lastMessage.errorMessage ?? "Pi provider error");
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

function makePrompt(requirements: string, port: number): string {
	return `Build a complete web application in the current directory from the requirement document at ${JSON.stringify(requirements)}. Read it in full, including all acceptance scenarios. Use reference assets from the same input directory when applicable.

The deployment installs dependencies and runs npm run build in frontend, then installs dependencies and runs npm run start in backend. Provide both package.json files. Build the frontend into frontend/dist and have the backend serve it, including navigation to client-side routes. Bind to 0.0.0.0 and read PORT with ${port} as the default. Include every required seed value and persistence behavior. The evaluator uses a clean application startup.

Implement actual application behavior for the scenarios. Use native controls, clear visible labels, semantic landmarks and accessible names as specified. Walk through every scenario in the input, including alternate and sequential paths. Keep the implementation runnable as you work. Before finishing, run a production build, verify that the server starts on a separate smoke-test port, and exercise representative user flows. Resolve failures you find. Finish by summarizing the implementation and checks.`;
}

run().catch((error: unknown) => {
	console.error(error instanceof Error ? error.message : String(error));
	process.exitCode = 1;
});
