const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const http = require("node:http");
const path = require("node:path");
const test = require("node:test");
const { chromium } = require("playwright");

const files = path.join(__dirname, "../av_sajha_menu/public/restaurant-menu");
const assetRoot = "/assets/av_sajha_menu/restaurant-menu/";
const source = {
	"/restaurant-menu": ["index.html", "text/html"],
	"/restaurant-menu-worker": ["worker.js", "application/javascript"],
	[assetRoot + "menu.css"]: ["menu.css", "text/css"],
	[assetRoot + "menu.js"]: ["menu.js", "application/javascript"],
};
const image = Buffer.from(
	"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAADklEQVR4AQEDAPz/AP//AwAB/9dKdlMAAAAASUVORK5CYII=",
	"base64"
);

test("downloads, opens offline, refreshes, and keeps a previous copy on failure", async () => {
	let title = "Grilled Mushroom";
	let unavailable = false;
	let revision = "initial";
	const server = http.createServer(async (request, response) => {
		const route = request.url;
		if (source[route]) {
			const [filename, mime] = source[route];
			response.setHeader("Content-Type", mime);
			if (route === "/restaurant-menu-worker") response.setHeader("Service-Worker-Allowed", "/restaurant-menu");
			const content = await fs.readFile(path.join(files, filename), "utf8");
			if (route === "/restaurant-menu") {
				response.setHeader("X-AV-Menu-Revision", revision);
				const html = content.replace('name="av-menu-revision" content="default"', 'name="av-menu-revision" content="' + revision + '"');
				response.end(revision === "edited"
					? html.replace("</head>", "<style>#restaurant-title { color: rgb(200, 30, 40); }</style></head>")
					: html);
			} else {
				response.end(content);
			}
		} else if (route.startsWith("/api/method/")) {
			response.setHeader("Content-Type", "application/json");
			response.statusCode = unavailable ? 503 : 200;
			const company = new URL(route, "http://localhost").searchParams.get("company") || "Cafe Rasta";
			const dishTitle = company === "Cafe Rasta North" ? "North Special" : title;
			response.end(JSON.stringify({ message: { title: company, company,
				companies: ["Cafe Rasta", "Cafe Rasta North"], sections: [
				{ title: "Food", items: [
					{ title: dishTitle, subcategory: "Lunch", description: "Served with herbs", breadcrumb: "Lunch / Grill / Specials",
					price: 8000, currency: "TZS", image: null, fallback_image: "/files/test.png" },
					{ title: "Chips", subcategory: "Sides", image: null },
				] },
			] } }));
		} else if (route === "/files/test.png") {
			response.writeHead(200, { "Content-Type": "image/png", "Content-Length": image.length });
			response.end(image);
		} else {
			response.writeHead(404).end();
		}
	});
	await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
	let browser;
	try {
		browser = await chromium.launch({ executablePath: process.env.AV_SAJHA_CHROMIUM_PATH });
		const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
		const page = await context.newPage();
		await page.goto("http://127.0.0.1:" + server.address().port + "/restaurant-menu");
		await page.getByText(title, { exact: true }).waitFor();
		await page.getByText("Served with herbs", { exact: true }).waitFor();
		assert.match(await page.locator(".dish-price").innerText(), /8,000/);
		assert.equal(await page.getByText("Lunch / Grill / Specials").isVisible(), false);
		await page.getByRole("checkbox", { name: "Show category paths" }).check();
		await page.getByText("Lunch / Grill / Specials").waitFor();
		await page.waitForFunction(() => Boolean(navigator.serviceWorker.controller));
		assert.equal(await page.locator(".dish-grid").first().evaluate((node) =>
			getComputedStyle(node).gridTemplateColumns.split(" ").length), 2);
		const sides = page.locator("summary", { hasText: "Sides" });
		assert.equal(await page.getByText("Chips", { exact: true }).isVisible(), false);
		await sides.click();
		await page.getByText("Chips", { exact: true }).waitFor();
		await sides.click();
		assert.equal(await page.getByText("Chips", { exact: true }).isVisible(), false);
		await context.setOffline(true);
		await page.reload();
		await page.getByText(title, { exact: true }).waitFor();
		await sides.click();
		await page.getByText("Chips", { exact: true }).waitFor();
		await page.waitForFunction(() => document.querySelector(".dish-photo")?.naturalWidth > 0);
		assert.ok(await page.getByRole("button", { name: "Sync menu" }).isDisabled());

		await context.setOffline(false);
		title = "Roasted Mushroom";
		revision = "edited";
		await page.getByRole("button", { name: "Sync menu" }).click();
		await page.getByText(title, { exact: true }).waitFor();
		await page.waitForFunction(() => document.querySelector('meta[name="av-menu-revision"]').content === "edited");
		assert.equal(await page.locator("#restaurant-title").evaluate((node) => getComputedStyle(node).color), "rgb(200, 30, 40)");
		unavailable = true;
		await page.getByRole("button", { name: "Sync menu" }).click();
		await page.getByRole("status").filter({ hasText: "Sync failed" }).waitFor();
		await page.getByText(title, { exact: true }).waitFor();
		await context.setOffline(true);
		await page.reload();
		await page.getByText(title, { exact: true }).waitFor();
		await page.waitForFunction(() => document.querySelector(".dish-photo")?.naturalWidth > 0);
		assert.equal(await page.locator("#restaurant-title").evaluate((node) => getComputedStyle(node).color), "rgb(200, 30, 40)");

		const picker = page.getByRole("combobox", { name: "Company" });
		assert.equal(await picker.inputValue(), "Cafe Rasta");
		await context.setOffline(false);
		unavailable = false;
		await picker.selectOption("Cafe Rasta North");
		await page.getByText("North Special", { exact: true }).waitFor();
		await context.setOffline(true);
		await page.reload();
		await page.getByText("North Special", { exact: true }).waitFor();
		await picker.selectOption("Cafe Rasta");
		await page.getByText(title, { exact: true }).waitFor();
	} finally {
		await browser?.close();
		server.close();
	}
});
