// Ophice load test, browser part (phamos/phamos#2430). Run by run.sh after the seed; see there.
//
// Opens /ophice as the load-test viewer in headless Chrome, twice:
//   desktop: 1440 x 900;
//   phone:   375 x 812, touch, 4x CPU throttling (stands in for a mid-range phone; a real phone
//            stays a manual check).
// Records the time until the map shows my chip, the get_space call (time and size), then pans
// for 5 s and zooms for 5 s while counting animation frames, then zooms out as far as the map
// goes and pans there for 5 s (the middle level of detail, #2431).
//
// --build <dir>: serve the Ophice page's scripts from this build (a branch's `yarn build` output,
// phamos/public/ophice) instead of what the server has, so a branch is measured without touching
// the bench's assets. --server <json> and --results <md> append one row to results.md.
// --shots <dir>: screenshots of each profile at the standard view and zoomed all the way out.

import fs from "node:fs"
import path from "node:path"
import { chromium } from "playwright-core"

const args = Object.fromEntries(
	process.argv
		.slice(2)
		.reduce((pairs, arg, i, all) => (arg.startsWith("--") ? [...pairs, [arg.slice(2), all[i + 1]]] : pairs), []),
)
const BASE = args.base || "http://127.0.0.1:8031"
const SID = args.sid
if (!SID) throw new Error("--sid is required (bench execute phamos.ophice.loadtest.session)")

const PROFILES = [
	{ key: "desktop", viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, isMobile: false, hasTouch: false, cpu: 1 },
	{ key: "phone", viewport: { width: 375, height: 812 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true, cpu: 4 },
]
const PAN_MS = 5000
const ZOOM_MS = 5000

const ASSET_PREFIX = "/assets/phamos/ophice/"

/** The tags that load the Ophice SPA, from a built index.html. */
function entryTags(html) {
	return (html.match(/<(script|link)\b[^>]*\/assets\/phamos\/ophice\/[^>]*>(\s*<\/script>)?/g) || []).join("\n")
}

async function routeBuild(context, buildDir) {
	const builtTags = entryTags(fs.readFileSync(path.join(buildDir, "index.html"), "utf8"))
	await context.route(`**${ASSET_PREFIX}**`, (route) => {
		const rel = new URL(route.request().url()).pathname.slice(ASSET_PREFIX.length)
		const file = path.resolve(buildDir, rel)
		if (!file.startsWith(path.resolve(buildDir) + path.sep) || !fs.existsSync(file)) return route.continue()
		return route.fulfill({ path: file })
	})
	await context.route(/\/ophice(\?.*)?$/, async (route) => {
		const response = await route.fetch()
		let html = await response.text()
		html = html.replace(/<(script|link)\b[^>]*\/assets\/phamos\/ophice\/assets\/[^>]*>(\s*<\/script>)?/g, "")
		html = html.replace("</head>", `${builtTags}\n</head>`)
		return route.fulfill({ response, body: html })
	})
}

async function countFrames(page, action) {
	await page.evaluate(() => {
		window.__frames = []
		const tick = (t) => {
			window.__frames.push(t)
			if (window.__frames.length < 100000 && !window.__stopFrames) requestAnimationFrame(tick)
		}
		window.__stopFrames = false
		requestAnimationFrame(tick)
	})
	await action()
	const frames = await page.evaluate(() => {
		window.__stopFrames = true
		return window.__frames
	})
	const gaps = frames.slice(1).map((t, i) => t - frames[i]).sort((a, b) => a - b)
	const seconds = (frames[frames.length - 1] - frames[0]) / 1000
	return {
		fps: Math.round(((frames.length - 1) / seconds) * 10) / 10,
		p95_frame_ms: Math.round(gaps[Math.floor(gaps.length * 0.95)] * 10) / 10,
		long_frames: gaps.filter((g) => g > 50).length,
	}
}

async function pan(page, box) {
	const cx = box.x + box.width / 2
	const cy = box.y + box.height / 2
	const r = Math.min(box.width, box.height) / 4
	const start = Date.now()
	await page.mouse.move(cx, cy)
	await page.mouse.down()
	let a = 0
	while (Date.now() - start < PAN_MS) {
		a += 0.15
		await page.mouse.move(cx + Math.cos(a) * r, cy + Math.sin(a) * r)
	}
	await page.mouse.up()
}

async function zoom(page, box) {
	await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
	await page.keyboard.down("Control")
	const start = Date.now()
	let step = 0
	while (Date.now() - start < ZOOM_MS) {
		// Ten notches in, ten out, again and again.
		await page.mouse.wheel(0, Math.floor(step / 10) % 2 ? 60 : -60)
		await page.waitForTimeout(16)
		step += 1
	}
	await page.keyboard.up("Control")
}

async function zoomAllOut(page, box) {
	await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
	await page.keyboard.down("Control")
	for (let i = 0; i < 40; i += 1) await page.mouse.wheel(0, 120)
	await page.keyboard.up("Control")
	await page.waitForTimeout(500)
}

async function shot(page, profile, name) {
	if (!args.shots) return
	fs.mkdirSync(args.shots, { recursive: true })
	await page.screenshot({ path: path.join(args.shots, `${profile.key}-${name}.png`) })
}

async function measureProfile(browser, profile) {
	const context = await browser.newContext({
		viewport: profile.viewport,
		deviceScaleFactor: profile.deviceScaleFactor,
		isMobile: profile.isMobile,
		hasTouch: profile.hasTouch,
		reducedMotion: "no-preference",
	})
	const url = new URL(BASE)
	await context.addCookies([{ name: "sid", value: SID, domain: url.hostname, path: "/" }])
	if (args.build) await routeBuild(context, path.resolve(args.build))
	const page = await context.newPage()
	if (profile.cpu > 1) {
		const cdp = await context.newCDPSession(page)
		await cdp.send("Emulation.setCPUThrottlingRate", { rate: profile.cpu })
	}
	// Page errors go to stderr: a map that never shows is otherwise only a timeout.
	page.on("pageerror", (error) => console.error(`[${profile.key}] page error:`, error.message))
	let space = null
	page.on("response", async (response) => {
		if (!response.url().includes("phamos.api.ophice.get_space")) return
		const body = await response.body().catch(() => null)
		const timing = response.request().timing()
		space = { ms: Math.round(timing.responseEnd), kb: body ? Math.round((body.length / 1024) * 10) / 10 : null }
	})
	await page.goto(`${BASE}/ophice`, { waitUntil: "commit" })
	try {
		await page.waitForSelector('[data-testid="my-chip"]', { timeout: 60000 })
	} catch (error) {
		const state = await page.evaluate(() => ({
			url: location.href,
			chip: document.querySelector('[data-testid="my-chip"]')?.getAttribute("style") ?? null,
			zoom: document.querySelector('[data-testid="zoom-level"]')?.textContent ?? null,
			text: document.body.innerText.slice(0, 300),
		}))
		console.error(`[${profile.key}] the map did not show:`, JSON.stringify(state))
		throw error
	}
	const visibleMs = Math.round(await page.evaluate(() => performance.now()))
	await page.waitForTimeout(1500)
	const chips = await page.locator('[data-testid="other-chip"]').count()
	const box = await page.locator('[data-testid="map-viewport"]').boundingBox()
	await shot(page, profile, "standard")
	const panned = await countFrames(page, () => pan(page, box))
	const zoomed = await countFrames(page, () => zoom(page, box))
	await zoomAllOut(page, box)
	const out = {
		zoom: Number.parseFloat(await page.locator('[data-testid="zoom-level"]').innerText()) / 100,
		detail: await page.locator('[data-testid="map-grid"]').getAttribute("data-detail"),
	}
	await shot(page, profile, "zoomed-out")
	const pannedOut = await countFrames(page, () => pan(page, box))
	await context.close()
	return {
		visible_s: Math.round(visibleMs / 100) / 10,
		chips_drawn: chips,
		get_space: space,
		pan: panned,
		zoom: zoomed,
		zoomed_out: { ...out, pan: pannedOut },
	}
}

function row(server, browser) {
	const d = browser.desktop
	const p = browser.phone
	const cells = [
		new Date().toLocaleDateString("sv-SE"),
		args.commit ? `\`${args.commit}\`` : "",
		`${server.seeded.areas} / ${server.seeded.chips} / ${server.seeded.boards}`,
		`${server.get_space_ms} ms, ${server.get_space_kb} KB`,
		`${server.get_space_areas} / ${server.get_space_chips}`,
		`${server.get_people_ms} ms, ${server.get_people_kb} KB`,
		`${server.moves_per_s} / ${server.published_per_s} / ${server.received_per_browser_per_s}`,
		`${d.visible_s} s / ${p.visible_s} s`,
		`${d.pan.fps} / ${d.zoom.fps}`,
		`${p.pan.fps} / ${p.zoom.fps}`,
		`${Math.round(d.zoomed_out.zoom * 100)} %: ${d.zoomed_out.pan.fps} / ${Math.round(p.zoomed_out.zoom * 100)} %: ${p.zoomed_out.pan.fps}`,
		args.note || "",
	]
	return `| ${cells.join(" | ")} |`
}

const browser = await chromium.launch({ channel: "chrome", headless: true })
const result = {}
try {
	for (const profile of PROFILES) result[profile.key] = await measureProfile(browser, profile)
} finally {
	await browser.close()
}
console.log(JSON.stringify(result, null, 1))
if (args.out) fs.writeFileSync(args.out, JSON.stringify(result, null, 1))
if (args.server && args.results) {
	const server = JSON.parse(fs.readFileSync(args.server, "utf8"))
	fs.appendFileSync(args.results, `${row(server, result)}\n`)
	console.log(`Row added to ${args.results}`)
}
