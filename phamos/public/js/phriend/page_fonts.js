// The page's own web fonts as one stylesheet with the font files inside, for html-to-image: its
// copy of the page can't load anything, and would be drawn in the system's font (#2621).

const SRC_URL = /url\(\s*(?:"([^"]+)"|'([^']+)'|([^"')]+))\s*\)/;

const face_key = (family, style, weight) => [family.replace(/["']/g, ""), style || "normal", weight || "normal"].join("|");

// The @font-face rules the page really uses: { text, url }, url absolute.
// sheets: document.styleSheets; faces: document.fonts
export function used_font_rules(sheets, faces, base) {
	const loaded = new Set([...faces].filter((f) => f.status === "loaded").map((f) => face_key(f.family, f.style, f.weight)));
	const used = [];
	for (const sheet of sheets) {
		let rules;
		try {
			rules = sheet.cssRules;
		} catch (e) {
			continue; // a stylesheet from another site can't be read
		}
		for (const rule of rules || []) {
			if (!/^@font-face/.test(rule.cssText)) continue;
			const get = (name) => rule.style.getPropertyValue(name);
			const match = rule.cssText.match(SRC_URL);
			if (!match || !loaded.has(face_key(get("font-family"), get("font-style"), get("font-weight")))) continue;
			used.push({ text: rule.cssText, url: new URL(match[1] || match[2] || match[3], sheet.href || base).href });
		}
	}
	return used;
}

export function with_font_inside(text, data_url) {
	return text.replace(/src:\s*url\([^)]*\)[^;}]*/, () => `src: url("${data_url}")`);
}

async function read_data_url(url) {
	const response = await fetch(url);
	if (!response.ok) throw new Error(`Font ${response.status}`);
	const blob = await response.blob();
	return new Promise((resolve, reject) => {
		const reader = new FileReader();
		reader.onload = () => resolve(reader.result);
		reader.onerror = () => reject(reader.error);
		reader.readAsDataURL(blob);
	});
}

const files = new Map(); // url -> Promise of the data URL, read once per page load

export async function page_font_css() {
	const rules = used_font_rules(document.styleSheets, document.fonts, document.baseURI);
	const css = await Promise.all(
		rules.map(async ({ text, url }) => {
			if (!files.has(url)) files.set(url, read_data_url(url));
			try {
				return with_font_inside(text, await files.get(url));
			} catch (e) {
				files.delete(url); // try again next time; this picture gets the system's font
				return "";
			}
		})
	);
	return css.join("\n");
}
