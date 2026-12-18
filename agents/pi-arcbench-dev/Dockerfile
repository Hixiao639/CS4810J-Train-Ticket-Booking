FROM node:22-bookworm
WORKDIR /agent
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
	&& npx --no-install playwright-core install-deps chromium \
	&& rm -rf /var/lib/apt/lists/*
COPY browser.mjs ./
RUN node --input-type=module -e 'import { launchBrowser } from "./browser.mjs"; const browser = await launchBrowser(); try { const page = await browser.newPage(); await page.goto("data:text/html,<title>Ready</title>"); if (await page.title() !== "Ready") throw new Error("Browser smoke check failed"); } finally { await browser.close(); }'
COPY index.ts scaffold.mjs ./
ENTRYPOINT ["node", "/agent/index.ts"]
