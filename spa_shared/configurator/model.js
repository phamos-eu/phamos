// Answers of the configurator (#2246): their shape, the downloadable file and the dependency hints.
// Pure functions without Vue or DOM, so the guest page and later the cockpit share them.
//
// The answers have the shape of an Implementation Configuration (#2245): the fields Sales filters
// on at the top, everything else in `answers`, a JSON object with its own schema version.

export const FILE_SCHEMA = 1
export const ANSWERS_SCHEMA = 1
export const STORAGE_KEY = "phamos-configurator"

// Implementation Item target levels. Not asked in step 1 (#2375): a chosen module is stored with 4 (live with
// real data) and the consultant changes it; values from staff mode or a file are kept.
export const LEVELS = [2, 3, 4, 5, 6]
export const DEFAULT_LEVEL = 4

export const PRIORITY_KEYS = ["time", "budget", "scope"]
export const MAIN_INTEREST = ["Frappe", "ERPNext", "Not sure"]
export const USED_BEFORE = ["Yes", "No", "Unknown"]
export const MIGRATION = ["none", "master_data", "open_items", "history"]
export const TRAINING = ["none", "key_users", "all_users"]

const MAX_TEXT = 2000
const MAX_LIST = 30
const MAX_DATES = 20
export const MAX_HOURS = 168
export const MAX_USERS = 100000

/** Answers before the first question: nothing chosen, nothing pre-ticked. */
export function emptyAnswers() {
	return {
		main_interest: "",
		used_erpnext_before: "",
		number_of_users: null,
		modules: [],
		hosting: "",
		sla: "",
		start_date: "",
		go_live_target: "",
		planned_hours_per_week: null,
		priority_order: "",
		skipped: [],
		answers: {
			schema: ANSWERS_SCHEMA,
			migration: "",
			integrations: [],
			// apps the visitor needs that the catalog doesn't list (#2377)
			other_apps: [],
			training: "",
			// [{date, label}]: dates the project should know about
			special_dates: [],
			different: "",
			challenge: "",
			wish: "",
			// Questions answered with "I don't know"; they are in `skipped` too.
			unknown: [],
		},
	}
}

function text(value, max = MAX_TEXT) {
	return typeof value === "string" ? value.slice(0, max) : ""
}

function oneOf(value, allowed) {
	return allowed.includes(value) ? value : ""
}

function isoDate(value) {
	return typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : ""
}

function keys(value) {
	if (!Array.isArray(value)) return []
	return [...new Set(value.filter((key) => typeof key === "string" && key).map((key) => key.slice(0, 60)))]
}

function priorityOrder(value) {
	const order = text(value, 40)
		.split(",")
		.map((key) => key.trim().toLowerCase())
		.filter(Boolean)
	const valid = order.every((key) => PRIORITY_KEYS.includes(key)) && new Set(order).size === order.length
	return valid ? order.join(",") : ""
}

/** A list of names as typed: trimmed, at most 140 characters each, no empty ones, at most MAX_LIST. */
function names(value) {
	return Array.isArray(value) ? value.map((name) => text(name, 140).trim()).filter(Boolean).slice(0, MAX_LIST) : []
}

function level(value) {
	const number = Number(value)
	return LEVELS.includes(number) ? number : DEFAULT_LEVEL
}

/** A whole number from `min` to `max`; null, "not answered", for anything else. */
function wholeNumber(value, min, max) {
	const number = Number.parseInt(value, 10)
	return number >= min && number <= max ? number : null
}

/** Rows {date, label} of "Dates to know"; rows without both are dropped. An old free text becomes one row. */
export function specialDates(value) {
	if (typeof value === "string") return value.trim() ? [{ date: "", label: text(value, 140).trim() }] : []
	if (!Array.isArray(value)) return []
	return value
		.filter((row) => row && typeof row === "object")
		.map((row) => ({ date: isoDate(row.date), label: text(row.label, 140).trim() }))
		.filter((row) => row.date || row.label)
		.slice(0, MAX_DATES)
}

/** A clean copy of `raw`: unknown keys dropped, every value in the shape the doctype accepts. */
export function normalizeAnswers(raw) {
	const source = raw && typeof raw === "object" ? raw : {}
	const inner = source.answers && typeof source.answers === "object" ? source.answers : {}
	const seen = new Set()
	const modules = []
	for (const row of Array.isArray(source.modules) ? source.modules : []) {
		const name = row && text(row.module, 140)
		if (!name || seen.has(name)) continue
		seen.add(name)
		modules.push({
			module: name,
			target_level: level(row.target_level),
			// files from before #2381 have no felt depth: a chosen module counts as the click default
			felt_depth: depth(row.felt_depth, CLICK_DEPTH) || CLICK_DEPTH,
			go_live_date: isoDate(row.go_live_date),
			// staff only (#2571); an empty one clears the stored date, a missing one leaves it
			...("went_live_on" in row ? { went_live_on: isoDate(row.went_live_on) } : {}),
			comments: text(row.comments),
		})
	}
	// A go-live before the start can't be meant: the go-live goes, the start stays (#2379).
	const start = isoDate(source.start_date)
	const goLive = isoDate(source.go_live_target)
	return {
		main_interest: oneOf(source.main_interest, MAIN_INTEREST),
		used_erpnext_before: oneOf(source.used_erpnext_before, USED_BEFORE),
		number_of_users: wholeNumber(source.number_of_users, 1, MAX_USERS),
		modules,
		hosting: text(source.hosting, 140),
		sla: text(source.sla, 140),
		start_date: start,
		go_live_target: start && goLive && goLive < start ? "" : goLive,
		planned_hours_per_week: wholeNumber(source.planned_hours_per_week, 0, MAX_HOURS),
		priority_order: priorityOrder(source.priority_order),
		skipped: keys(source.skipped),
		answers: {
			schema: ANSWERS_SCHEMA,
			migration: oneOf(inner.migration, MIGRATION),
			integrations: names(inner.integrations),
			other_apps: names(inner.other_apps),
			training: oneOf(inner.training, TRAINING),
			special_dates: specialDates(inner.special_dates),
			different: text(inner.different),
			challenge: text(inner.challenge),
			wish: text(inner.wish),
			unknown: keys(inner.unknown),
		},
	}
}

/** Short fingerprint of the offered modules, so a file shows which catalog it was made with. */
export function catalogHash(names) {
	// FNV-1a, 32 bit, over the sorted names: stable across browsers, no crypto API needed.
	let hash = 0x811c9dc5
	const source = [...names].sort().join("\n")
	for (let i = 0; i < source.length; i++) {
		hash ^= source.charCodeAt(i)
		hash = Math.imul(hash, 0x01000193) >>> 0
	}
	return hash.toString(16).padStart(8, "0")
}

function localDate(date) {
	const pad = (n) => String(n).padStart(2, "0")
	return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

/** The file "Download my answers" saves: {filename, content}. */
export function buildFile(answers, moduleNames, date = new Date()) {
	const data = { schema: FILE_SCHEMA, catalog: catalogHash(moduleNames), answers: normalizeAnswers(answers) }
	return {
		filename: `phamos-configuration-${localDate(date)}.json`,
		content: JSON.stringify(data, null, 2),
	}
}

export class ConfiguratorFileError extends Error {
	/** @param {"unreadable"|"schema"} code */
	constructor(code) {
		super(code)
		this.code = code
	}
}

/**
 * Read a downloaded file back, in the browser only.
 * @param {string} content the file's text
 * @param {{modules: string[], hosting?: string[], sla?: string[]}} offered what the catalog offers now
 * @returns {{answers: object, dropped: string[]}} the answers, and what is no longer offered
 * @throws {ConfiguratorFileError} "unreadable" for no JSON / no answers, "schema" for another schema
 */
export function readFile(content, offered) {
	let data
	try {
		data = JSON.parse(content)
	} catch (e) {
		throw new ConfiguratorFileError("unreadable")
	}
	if (!data || typeof data !== "object" || Array.isArray(data)) throw new ConfiguratorFileError("unreadable")
	if (data.schema !== FILE_SCHEMA) throw new ConfiguratorFileError("schema")
	if (!data.answers || typeof data.answers !== "object") throw new ConfiguratorFileError("unreadable")
	const innerSchema = data.answers.answers?.schema
	if (innerSchema !== undefined && innerSchema !== ANSWERS_SCHEMA) throw new ConfiguratorFileError("schema")

	const answers = normalizeAnswers(data.answers)
	const modules = new Set(offered.modules || [])
	const dropped = answers.modules.filter((row) => !modules.has(row.module)).map((row) => row.module)
	answers.modules = answers.modules.filter((row) => modules.has(row.module))
	for (const field of ["hosting", "sla"]) {
		if (answers[field] && !(offered[field] || []).includes(answers[field])) {
			dropped.push(answers[field])
			answers[field] = ""
		}
	}
	return { answers, dropped }
}

// --- modules ------------------------------------------------------------------------------------

export function isChosen(answers, module) {
	return answers.modules.some((row) => row.module === module)
}

// The customer's felt depth per module, 0–10 (#2381): 0 is "not chosen", a click on a card starts at 5.
export const MAX_DEPTH = 10
export const CLICK_DEPTH = 5

/** A felt depth as a whole number from 0 to 10; `fallback` for anything that isn't a number. */
export function depth(value, fallback = CLICK_DEPTH) {
	const number = Math.round(Number(value))
	return Number.isFinite(number) && value !== "" && value !== null ? Math.min(MAX_DEPTH, Math.max(0, number)) : fallback
}

/** The felt depth of `module`, 0 when it isn't chosen. */
export function depthOf(answers, module) {
	return answers.modules.find((row) => row.module === module)?.felt_depth ?? 0
}

/** Set the felt depth of `module`: above 0 chooses it, 0 forgets it (#2381). */
export function setDepth(answers, module, value) {
	const felt = depth(value, 0)
	const row = answers.modules.find((r) => r.module === module)
	if (!felt) answers.modules = answers.modules.filter((r) => r.module !== module)
	else if (row) row.felt_depth = felt
	else answers.modules.push({ module, target_level: DEFAULT_LEVEL, felt_depth: felt, go_live_date: "", comments: "" })
	return answers
}

/** A click on a card: choose `module` at depth 5, or forget it when it is chosen. */
export function toggleModule(answers, module) {
	return setDepth(answers, module, isChosen(answers, module) ? 0 : CLICK_DEPTH)
}

/** Only ever called by the visitor's click on "Add" or "Add to my configuration": dependencies are never added by themselves. */
export function addModule(answers, module) {
	if (!isChosen(answers, module)) toggleModule(answers, module)
	return answers
}

/**
 * The module a link asked to add (#2546): chosen when the catalog offers it, next to what was chosen before.
 * @returns {object|null} its catalog entry, or null when it is not offered
 */
export function addFromLink(answers, name, catalog) {
	const entry = name ? catalog.find((m) => m.name === name) : null
	if (!entry) return null
	addModule(answers, entry.name)
	markAnswered(answers, entry.kind === "ERPNext module" ? "modules" : "apps")
	return entry
}

/**
 * What chosen modules usually need but is not chosen: one hint per missing module that the
 * catalog offers. Showing a hint changes nothing; only "Add" does.
 * @returns {{for: string, module: string, title: string, strength: string, strength_label: string, reason: string}[]}
 */
/** The heading a catalog entry is grouped under in stage C. */
export function kindOf(module) {
	return module.kind_label || module.kind || ""
}

/** Entries ordered by kind, kinds in the order they first appear, catalog order within a kind (stable). */
export function groupedByKind(modules) {
	const kinds = [...new Set(modules.map(kindOf))]
	return [...modules].sort((a, b) => kinds.indexOf(kindOf(a)) - kinds.indexOf(kindOf(b)))
}

export function dependencyHints(answers, catalog) {
	const byName = new Map(catalog.map((entry) => [entry.name, entry]))
	const hints = []
	for (const row of answers.modules) {
		for (const dep of byName.get(row.module)?.dependencies || []) {
			if (isChosen(answers, dep.module) || !byName.has(dep.module)) continue
			hints.push({
				for: row.module,
				module: dep.module,
				title: byName.get(dep.module).title || dep.module,
				strength: dep.strength,
				strength_label: dep.strength_label || dep.strength,
				reason: dep.reason || "",
			})
		}
	}
	return hints
}

/** The go-live date of one chosen module; "" means together with the whole system. */
export function setModuleGoLive(answers, module, date) {
	const row = answers.modules.find((r) => r.module === module)
	if (row) row.go_live_date = isoDate(date)
	return answers
}

/** The day a module of a past project really went live (#2571), set by staff; "" clears it. */
export function setModuleWentLive(answers, module, date) {
	const row = answers.modules.find((r) => r.module === module)
	if (row) row.went_live_on = isoDate(date)
	return answers
}

// --- skipped questions --------------------------------------------------------------------------

/** "Skip" (unknown false) or "I don't know" (unknown true): the key goes to `skipped`. */
export function markSkipped(answers, key, unknown = false) {
	if (!answers.skipped.includes(key)) answers.skipped.push(key)
	const list = answers.answers.unknown
	const index = list.indexOf(key)
	if (unknown && index === -1) list.push(key)
	if (!unknown && index !== -1) list.splice(index, 1)
	return answers
}

/**
 * "Not decided yet" (hosting, support, #2378): an answer the visitor chose, so the question is not listed as
 * skipped, but it stays in `unknown` so phamos sees it still has to be advised on.
 */
export function markUndecided(answers, key) {
	answers.skipped = answers.skipped.filter((k) => k !== key)
	if (!answers.answers.unknown.includes(key)) answers.answers.unknown.push(key)
	return answers
}

/** An answer was given: the question is no longer skipped. */
export function markAnswered(answers, key) {
	answers.skipped = answers.skipped.filter((k) => k !== key)
	answers.answers.unknown = answers.answers.unknown.filter((k) => k !== key)
	return answers
}

// --- browser storage ----------------------------------------------------------------------------

/** Saved progress {answers, screen} from `storage`, or null; storage may be missing or refuse. */
export function loadProgress(storage) {
	try {
		const raw = storage?.getItem(STORAGE_KEY)
		if (!raw) return null
		const data = JSON.parse(raw)
		return { answers: normalizeAnswers(data.answers), screen: typeof data.screen === "string" ? data.screen : "" }
	} catch (e) {
		return null
	}
}

export function saveProgress(storage, answers, screen) {
	try {
		storage?.setItem(STORAGE_KEY, JSON.stringify({ answers, screen }))
		return true
	} catch (e) {
		return false
	}
}

export function clearProgress(storage) {
	try {
		storage?.removeItem(STORAGE_KEY)
	} catch (e) {
		// private mode or blocked storage: nothing was saved either
	}
}

/**
 * The ranking as shown (#2382): the stored order, then any option it lacks in the screen's own order.
 * `stored` is "budget,time,scope" or ""; `keys` are the screen's options.
 */
export function shownOrder(stored, keys) {
	const order = (stored || "").split(",").filter((key) => keys.includes(key))
	return [...new Set([...order, ...keys])]
}

/** `list` with the entry at `from` moved to `to` (both clamped); a new array, the old one stays. */
export function moveItem(list, from, to) {
	const next = [...list]
	if (from < 0 || from >= next.length) return next
	const [entry] = next.splice(from, 1)
	next.splice(Math.max(0, Math.min(to, next.length)), 0, entry)
	return next
}
