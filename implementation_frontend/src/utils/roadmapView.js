// The Roadmap page's logic without Vue or the DOM (#2035), so Vitest covers it: turning
// get_roadmap (#2033) into RoadmapGantt rows (#2034), the viewer's remembered settings, the
// redirect of the old Planning page, and proposing a chapter's dates or level (#2243).

import { estimateToPropose } from "./hours.js"

export const ZOOMS = ["week", "month", "quarter"]
export const PREFS_KEY = "implementation-cockpit-roadmap"
const DEFAULT_PREFS = { zoom: "month", showBaseline: false }

// Staff see these chapters faded; customers don't get them from the server.
const FADED_STATUSES = ["Draft", "Cancelled"]

/**
 * Zoom and baseline toggle as this viewer left them. Storage may be missing or throw (private
 * windows, blocked site data): the defaults apply then.
 */
export function loadPrefs(storage) {
	try {
		const saved = JSON.parse(storage?.getItem(PREFS_KEY) || "null") || {}
		return {
			zoom: ZOOMS.includes(saved.zoom) ? saved.zoom : DEFAULT_PREFS.zoom,
			showBaseline: saved.showBaseline === true,
		}
	} catch (e) {
		return { ...DEFAULT_PREFS }
	}
}

/** Remembers zoom and toggle; a storage that throws is ignored (the page works without it). */
export function savePrefs(storage, prefs) {
	try {
		storage?.setItem(PREFS_KEY, JSON.stringify({ zoom: prefs.zoom, showBaseline: Boolean(prefs.showBaseline) }))
		return true
	} catch (e) {
		return false
	}
}

/** The old Planning placeholder now opens the Roadmap of the same implementation. */
export function planningRedirect(to) {
	return { name: "Roadmap", params: { implementation: to.params.implementation } }
}

// Chapters that take proposals: agreed ones (#2219 decisions 1 and 8). A Draft chapter is edited
// directly, a cancelled one isn't planned any more.
const NOT_PROPOSABLE = ["Draft", "Cancelled"]

/** Whether the viewer may propose a change for this chapter bar. */
export function canProposeFor(bar, canPropose) {
	return Boolean(canPropose && bar?.chapter && !NOT_PROPOSABLE.includes(bar.status))
}

/** The open proposal of a type ("Dates", "Target level") on a chapter bar, or null. */
export function openProposal(bar, changeType) {
	return (bar?.proposals || []).find((p) => p.change_type === changeType) || null
}

function proposedValue(proposal, field) {
	return proposal?.values?.find((v) => v.field === field)?.new
}

/**
 * Where the bar would sit with its open date proposal: the proposed dates, the current one for a
 * date not proposed. Null without an open date proposal.
 */
export function proposalDates(bar) {
	const dates = openProposal(bar, "Dates")
	if (!dates) return null
	const start = proposedValue(dates, "planned_start") ?? bar.planned_start
	const end = proposedValue(dates, "target_date") ?? bar.target_date
	return start && end ? { start, end } : null
}

/**
 * What the proposal dialog sends: one proposal per change type, with only the values that differ
 * from the chapter's. A type with an open proposal is left out (one open per record and type,
 * #2219 decision 7). Dates as "YYYY-MM-DD", the level as a number, the estimate as both figures.
 */
export function proposalsToSend(bar, form) {
	const out = []
	const dates = {}
	if (form.planned_start && form.planned_start !== bar.planned_start) dates.planned_start = form.planned_start
	if (form.target_date && form.target_date !== bar.target_date) dates.target_date = form.target_date
	if (Object.keys(dates).length && !openProposal(bar, "Dates")) out.push({ change_type: "Dates", values: dates })
	const level = Number(form.target_level)
	if (level && level !== Number(bar.target_level) && !openProposal(bar, "Target level")) {
		out.push({ change_type: "Target level", values: { target_level: level } })
	}
	const estimate = estimateToPropose(bar, form).values
	if (estimate && !openProposal(bar, "Estimate")) out.push({ change_type: "Estimate", values: estimate })
	return out
}

// `web_url` is an editable field: only http(s) links become an href, never `javascript:`.
function safeUrl(url) {
	return typeof url === "string" && /^https?:\/\//i.test(url.trim()) ? url.trim() : null
}

/**
 * The level step of a chapter: from its level when the plan was agreed (`start_level`, from the
 * baseline) to its target, filled up to the current level. Without a baseline row the step
 * starts at the current level (what is still ahead); without either there is no step.
 */
export function levelStep(bar) {
	const target = bar?.target_level || null
	const current = bar?.current_level || null
	const start = bar?.start_level || current
	return { from: target && start ? Math.min(start, target) : null, to: target, current }
}

function toBar(bar) {
	const step = levelStep(bar)
	return {
		name: bar.name,
		label: bar.title || bar.name,
		start: bar.planned_start,
		end: bar.target_date,
		fromLevel: step.from,
		toLevel: step.to,
		currentLevel: step.current,
		// a done chapter (target level reached) comes without slack and is never critical
		critical: Boolean(bar.critical),
		faded: FADED_STATUSES.includes(bar.status),
		slackDays: bar.slack_days ?? null,
		shiftDays: bar.baseline?.shift_days ?? null,
		baseline: bar.baseline?.planned_start && bar.baseline?.target_date ? { start: bar.baseline.planned_start, end: bar.baseline.target_date } : null,
		// an open proposal (#2243): a dashed outline at the proposed dates, and a "proposed" pill
		proposal: proposalDates(bar),
		proposed: Boolean(bar.proposals?.length),
	}
}

function toEvent(event) {
	return { name: event.name, label: event.title || event.name, date: event.date, status: event.kind === "finished" ? "finished" : "planned" }
}

function chapterCount(bars) {
	return bars.filter((b) => b.chapter).length
}

/**
 * get_roadmap → RoadmapGantt props. One row per module; "No module" last, only when it has
 * something to draw. `translate` is `__`, passed in so this file stays free of the boot data.
 */
export function ganttData(roadmap, translate = (text, args) => text.replace(/\{(\d+)\}/g, (_, i) => args?.[i] ?? "")) {
	if (!roadmap) return { rows: [], dependencies: [], markers: [] }
	const sublabel = (bars) => {
		const n = chapterCount(bars)
		return n ? translate(n === 1 ? "1 chapter" : "{0} chapters", [n]) : ""
	}
	const rows = (roadmap.modules || []).map((m) => ({
		name: `module:${m.module}`,
		label: m.label || m.module,
		sublabel: sublabel(m.bars || []),
		bars: (m.bars || []).map(toBar),
		events: (m.events || []).map(toEvent),
	}))
	const none = roadmap.no_module || {}
	if ((none.bars || []).length || (none.events || []).length) {
		rows.push({
			name: "module:",
			label: translate("No module"),
			sublabel: sublabel(none.bars || []),
			bars: (none.bars || []).map(toBar),
			events: (none.events || []).map(toEvent),
		})
	}
	const markers = (roadmap.markers || []).map((m) => ({
		name: m.name,
		type: m.type,
		title: m.title,
		date: m.date,
		url: m.type === "milestone" ? safeUrl(m.web_url) : null,
		late: (m.late_features || []).map((f) => f.title || f.name),
	}))
	return { rows, dependencies: roadmap.dependencies || [], markers }
}

/** Every bar of the roadmap by name, with the module row it sits on. */
export function barsByName(roadmap) {
	const out = new Map()
	const rows = [...(roadmap?.modules || []), { module: null, ...(roadmap?.no_module || {}) }]
	for (const row of rows) for (const bar of row.bars || []) out.set(bar.name, { ...bar, module: row.module })
	return out
}

/** Chapters this one waits for, and the ones waiting for it, as bars (for the side panel). */
export function chapterLinks(roadmap, name) {
	const bars = barsByName(roadmap)
	const deps = roadmap?.dependencies || []
	const pick = (list) => list.filter((n) => bars.has(n)).map((n) => bars.get(n))
	return {
		dependsOn: pick(deps.filter((d) => d.to === name).map((d) => d.from)),
		neededBy: pick(deps.filter((d) => d.from === name).map((d) => d.to)),
	}
}

/** A feature's dots of the roadmap, for the stack list: title, planned or finished, date. */
export function stackFeatures(roadmap, names) {
	const events = [...(roadmap?.modules || []).flatMap((m) => m.events || []), ...(roadmap?.no_module?.events || [])]
	return (names || []).map((name) => {
		const own = events.filter((e) => e.name === name)
		const finished = own.find((e) => e.kind === "finished")
		const shown = finished || own.find((e) => e.kind === "planned") || {}
		return { name, title: shown.title || name, kind: finished ? "finished" : "planned", date: shown.date || null }
	})
}

/**
 * Whether a key press closes the side panel: Esc, unless a popover is open (it closes first) or
 * the key went to a field, where Esc means "leave the field" and must not discard what was typed.
 */
export function closesPanel(event, dialogOpen = false) {
	if (event?.key !== "Escape" || dialogOpen) return false
	return !event.target?.closest?.('input, textarea, select, [contenteditable=""], [contenteditable="true"]')
}
