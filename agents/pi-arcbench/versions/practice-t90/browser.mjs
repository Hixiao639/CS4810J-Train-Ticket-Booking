import { existsSync } from "node:fs";
import chromiumBinary from "@sparticuz/chromium";
import { chromium } from "playwright-core";

const arm64Release =
	"https://github.com/Sparticuz/chromium/releases/download/v143.0.4/chromium-v143.0.4-pack.arm64.tar";

/** Launch the browser available in the generation environment. */
export async function launchBrowser() {
	if (process.env.PI_CHROMIUM_PATH) {
		return chromium.launch({ executablePath: process.env.PI_CHROMIUM_PATH });
	}
	if (process.platform !== "linux" || existsSync(chromium.executablePath())) return chromium.launch();
	return chromium.launch({
		executablePath: await chromiumBinary.executablePath(process.arch === "arm64" ? arm64Release : undefined),
		args: chromiumBinary.args,
	});
}
