(() => {
	"use strict";

	const API = "/api/method/av_sajha_menu.offline_menu.get_menu";
	const DATABASE = "av-sajha-restaurant-menu";
	const SNAPSHOT = "current";
	const MAX_IMAGE_BYTES = 2 * 1024 * 1024;
	const MAX_TOTAL_BYTES = 64 * 1024 * 1024;
	const status = document.getElementById("status");
	const syncButton = document.getElementById("sync-menu");
	const navigation = document.getElementById("menu-nav");
	const list = document.getElementById("menu-list");
	const hero = document.getElementById("hero-photo");
	const options = document.getElementById("menu-options");
	const objectUrls = new Map();
	let saved;
	let busy = false;
	let offlineReady = false;

	const database = new Promise((resolve, reject) => {
		if (!window.indexedDB) return reject(new Error("Local storage is unavailable"));
		const request = indexedDB.open(DATABASE, 1);
		request.onupgradeneeded = () => request.result.createObjectStore("menus");
		request.onsuccess = () => resolve(request.result);
		request.onerror = () => reject(request.error);
		request.onblocked = () => reject(new Error("Local storage is busy"));
	});

	async function readMenu(key = SNAPSHOT) {
		const db = await database;
		return new Promise((resolve, reject) => {
			const request = db.transaction("menus").objectStore("menus").get(key);
			request.onsuccess = () => resolve(request.result);
			request.onerror = () => reject(request.error);
		});
	}

	async function writeMenu(snapshot) {
		const db = await database;
		return new Promise((resolve, reject) => {
			const transaction = db.transaction("menus", "readwrite");
			transaction.oncomplete = resolve;
			transaction.onabort = () => reject(transaction.error);
			const menus = transaction.objectStore("menus");
			menus.put(snapshot, SNAPSHOT);
			if (snapshot.menu.company) menus.put(snapshot, "company:" + snapshot.menu.company);
		});
	}

	function element(tag, className, value) {
		const node = document.createElement(tag);
		if (className) node.className = className;
		if (value != null) node.textContent = value;
		return node;
	}

	const companyPicker = element("label", "menu-company-picker", "Company");
	const companySelect = element("select");
	companyPicker.append(companySelect);
	companyPicker.hidden = true;
	(document.getElementById("restaurant-title").closest("header") || document.body).prepend(companyPicker);

	function renderCompanies() {
		const companies = saved?.menu.companies || [];
		companyPicker.hidden = !companies.length;
		companySelect.replaceChildren();
		for (const name of companies) {
			const option = element("option", "", name);
			option.value = name;
			option.selected = name === saved.menu.company;
			companySelect.append(option);
		}
		companySelect.disabled = busy || companies.length < 2;
	}

	function safeImage(path) {
		if (typeof path !== "string" || !path.startsWith("/files/")) return false;
		const url = new URL(path, location.origin);
		return url.origin === location.origin && url.pathname.startsWith("/files/");
	}

	function render(snapshot) {
		renderCompanies();
		for (const url of objectUrls.values()) URL.revokeObjectURL(url);
		objectUrls.clear();
		for (const [path, blob] of snapshot.images) objectUrls.set(path, URL.createObjectURL(blob));

		const { title, sections } = snapshot.menu;
		document.title = title + " · Menu";
		document.getElementById("restaurant-title").textContent = title;
		const firstPhoto = objectUrls.values().next().value;
		hero.hidden = !firstPhoto;
		if (firstPhoto) hero.src = firstPhoto;
		else hero.removeAttribute("src");
		navigation.replaceChildren();
		navigation.hidden = sections.length < 2;
		options.hidden = !sections.length;
		list.replaceChildren();
		if (!sections.length) {
			list.append(element("p", "", "There are no dishes on the menu right now."));
			return;
		}

		sections.forEach((section, index) => {
			const sectionNode = element("section", "menu-section");
			sectionNode.id = "category-" + (index + 1);
			const link = element("a", "", section.title);
			link.href = "#" + sectionNode.id;
			navigation.append(link);
			sectionNode.append(element("h2", "", section.title));
			const grids = new Map();
			for (const item of section.items) {
				const subcategory = item.subcategory || "";
				if (!grids.has(subcategory)) {
					const grid = element("div", "dish-grid");
					if (subcategory) {
						const disclosure = element("details", "menu-subcategory");
						disclosure.open = grids.size === 0;
						disclosure.append(element("summary", "menu-subcategory-title", subcategory), grid);
						sectionNode.append(disclosure);
					} else {
						// Menus saved before subcategory sections still reopen offline.
						sectionNode.append(grid);
					}
					grids.set(subcategory, grid);
				}
				const card = element("article", "dish");
				const imageUrl = objectUrls.get(item.image) || objectUrls.get(item.fallback_image);
				if (imageUrl) {
					const img = element("img", "dish-photo");
					img.src = imageUrl;
					img.alt = "";
					img.loading = "lazy";
					card.append(img);
				}
				const copy = element("div", "dish-copy");
				if (item.breadcrumb) copy.append(element("p", "dish-breadcrumb", item.breadcrumb));
				const heading = element("div", "dish-heading");
				heading.append(element("h3", "dish-name", item.title));
				if (typeof item.price === "number" && item.currency) {
					const price = new Intl.NumberFormat(document.documentElement.lang, {
						style: "currency", currency: item.currency,
					}).format(item.price);
					heading.append(element("span", "dish-price", price));
				}
				copy.append(heading);
				if (item.description) copy.append(element("p", "dish-description", item.description));
				card.append(copy);
				grids.get(subcategory).append(card);
			}
			list.append(sectionNode);
		});
	}

	async function downloadImages(menu) {
		const paths = [...new Set(menu.sections.flatMap((section) =>
			section.items.flatMap((item) => [item.image, item.fallback_image])
		).filter(safeImage))];
		const previous = new Map(saved?.images || []);
		const images = new Map();
		let total = 0;
		let cursor = 0;

		async function download() {
			while (cursor < paths.length && total < MAX_TOTAL_BYTES) {
				const path = paths[cursor++];
				let blob;
				try {
					const response = await fetch(path, {
						cache: "no-store",
						credentials: "omit",
						redirect: "error",
						signal: AbortSignal.timeout?.(12000),
					});
					const mime = response.headers.get("Content-Type") || "";
					const size = Number(response.headers.get("Content-Length"));
					if (response.ok && /^image\/(avif|gif|jpeg|png|webp)(?:;|$)/i.test(mime) && size <= MAX_IMAGE_BYTES) {
						blob = await response.blob();
					}
				} catch {
					// A temporary image failure can reuse the previously saved photo.
				}
				if (!blob?.size || blob.size > MAX_IMAGE_BYTES) blob = previous.get(path);
				if (blob?.size && total + blob.size <= MAX_TOTAL_BYTES) {
					images.set(path, blob);
					total += blob.size;
				}
			}
		}

		await Promise.all(Array.from({ length: Math.min(paths.length, 6) }, download));
		return { images, missing: paths.length - images.size };
	}

	function savedStatus() {
		if (busy) return;
		syncButton.disabled = !navigator.onLine;
		if (!saved) {
			status.textContent = navigator.onLine ? "Sync to download the menu." : "Connect once to download the menu.";
			return;
		}
		const date = new Date(saved.syncedAt).toLocaleString();
		status.textContent =
			(navigator.onLine ? (offlineReady ? "Saved for offline use" : "Menu saved") : "Offline · Showing saved menu") +
			" · " + date + (saved.missing ? " · Some photos were unavailable" : "");
	}

	async function refreshPage() {
		const response = await fetch("/restaurant-menu", {
			cache: "no-store",
			credentials: "omit",
			headers: { "X-AV-Menu-Refresh": "1" },
			signal: AbortSignal.timeout?.(12000),
		});
		const revision = response.headers.get("X-AV-Menu-Revision");
		if (!response.ok || !revision) throw new Error("Page refresh failed");
		const current = document.querySelector('meta[name="av-menu-revision"]').content;
		if (revision !== current) window.location.reload();
	}

	async function sync(company = saved?.menu.company) {
		if (busy || !navigator.onLine) return;
		busy = true;
		syncButton.disabled = true;
		companySelect.disabled = true;
		status.textContent = "Syncing the menu, photos, and page design…";
		let failed = false;
		try {
			const url = company ? API + "?company=" + encodeURIComponent(company) : API;
			const response = await fetch(url, { cache: "no-store", credentials: "omit", signal: AbortSignal.timeout?.(45000) });
			if (!response.ok) throw new Error("Menu request failed");
			const { message: menu } = await response.json();
			if (typeof menu?.title !== "string" || !Array.isArray(menu.sections)) throw new Error("Invalid menu");
			const { images, missing } = await downloadImages(menu);
			const snapshot = { menu, images, missing, syncedAt: new Date().toISOString() };
			await writeMenu(snapshot);
			saved = snapshot;
			render(saved);
			try {
				await refreshPage();
			} catch {
				failed = true;
				status.textContent = "Menu saved. The page design couldn’t be refreshed.";
			}
		} catch {
			failed = true;
			status.textContent = saved ? "Sync failed. Showing the last saved menu." : "The menu couldn’t be saved. Try Sync menu again.";
		} finally {
			busy = false;
			syncButton.disabled = !navigator.onLine;
			renderCompanies();
			if (!failed) savedStatus();
		}
	}

	document.getElementById("show-breadcrumbs").addEventListener("change", (event) => {
		list.classList.toggle("show-breadcrumbs", event.target.checked);
	});
	syncButton.addEventListener("click", () => sync());
	companySelect.addEventListener("change", async () => {
		const company = companySelect.value;
		if (navigator.onLine) {
			await sync(company);
			return;
		}
		busy = true;
		companySelect.disabled = true;
		try {
			const snapshot = await readMenu("company:" + company);
			if (!snapshot) throw new Error("Menu unavailable offline");
			snapshot.menu.companies = saved.menu.companies;
			await writeMenu(snapshot);
			saved = snapshot;
			render(saved);
		} catch {
			status.textContent = "This company’s menu hasn’t been downloaded on this device.";
			return;
		} finally {
			busy = false;
			renderCompanies();
		}
		savedStatus();
	});
	window.addEventListener("online", savedStatus);
	window.addEventListener("offline", savedStatus);
	if ("serviceWorker" in navigator) {
		navigator.serviceWorker.register("/restaurant-menu-worker", { scope: "/restaurant-menu" })
			.then(() => navigator.serviceWorker.ready)
			.then(() => { offlineReady = true; if (saved) savedStatus(); })
			.catch(() => {});
	}

	(async () => {
		try {
			saved = await readMenu();
			if (saved) render(saved);
		} catch {
			status.textContent = "This browser couldn’t open local menu storage.";
			return;
		}
		savedStatus();
		if (!saved?.menu.company && navigator.onLine) await sync();
	})();
})();
