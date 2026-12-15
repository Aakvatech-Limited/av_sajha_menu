const PREFIX = "av-sajha-restaurant-shell-";
const CACHE = PREFIX + "v2";
const PAGE = "/restaurant-menu";
const ASSETS = "/assets/av_sajha_menu/restaurant-menu/";
const SHELL = [PAGE, ASSETS + "menu.css", ASSETS + "menu.js"];

self.addEventListener("install", (event) => {
	event.waitUntil((async () => {
		const cache = await caches.open(CACHE);
		await cache.addAll(SHELL.map((path) => new Request(path, { cache: "reload" })));
		await self.skipWaiting();
	})());
});

self.addEventListener("activate", (event) => {
	event.waitUntil((async () => {
		for (const name of await caches.keys()) {
			if (name.startsWith(PREFIX) && name !== CACHE) await caches.delete(name);
		}
		await self.clients.claim();
	})());
});

self.addEventListener("fetch", (event) => {
	const url = new URL(event.request.url);
	const path = url.pathname === PAGE + "/" ? PAGE : url.pathname;
	if (event.request.method !== "GET" || url.origin !== self.location.origin || !SHELL.includes(path)) return;
	event.respondWith((async () => {
		const cache = await caches.open(CACHE);
		if (path === PAGE && event.request.headers.has("X-AV-Menu-Refresh")) {
			const response = await fetch(event.request);
			if (response.ok && response.headers.has("X-AV-Menu-Revision")) {
				await cache.put(PAGE, response.clone());
			}
			return response;
		}
		return (await cache.match(path)) || fetch(event.request);
	})());
});
