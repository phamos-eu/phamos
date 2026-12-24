// A Jitsi call in its own browser window: encounter calls and meeting areas (#2108, #2078).

/**
 * Address of the call page: the room on its Jitsi host, with my name filled in.
 * @param {{ domain: string, room: string }} video  the call: an encounter's (open_encounter) or an area's
 * @param {string} displayName  my name in the call
 * @param {{ startOff?: boolean }} options  startOff: I was approached and join muted (#2292), see jitsiStartConfig
 * @returns {string} the URL, or "" without a call
 */
export function jitsiCallUrl(video, displayName = "", { startOff = false } = {}) {
	const domain = String(video?.domain || "").trim().replace(/^https?:\/\//, "").replace(/\/+$/, "")
	const room = String(video?.room || "").trim()
	if (!domain || !room || /[/\\?#@\s]/.test(domain)) return ""
	// Jitsi reads settings from the fragment as JSON values; the fragment never reaches a server.
	// The same start as the embedded call (jitsiStartConfig).
	const settings = [
		`config.startWithAudioMuted=${startOff}`,
		`config.startWithVideoMuted=${startOff}`,
		"config.prejoinConfig.enabled=false",
		// The legacy name of the same switch, for older self-hosted Jitsi: keep both.
		"config.prejoinPageEnabled=false",
	]
	if (startOff) settings.push("config.disableInitialGUM=true")
	if (displayName) settings.push(`userInfo.displayName=${encodeURIComponent(JSON.stringify(displayName))}`)
	return `https://${domain}/${encodeURIComponent(room)}#${settings.join("&")}`
}

/**
 * Start settings of the embedded call. Whoever walks up starts with mic and camera on, straight in
 * without the pre-join screen (#2108); the browser still asks once for the permission. The person
 * being approached joins the same way (#2292), unless they join muted (startOff, see
 * encounterOpening): then they hear the other, but both are off, and Jitsi touches no device yet
 * (disableInitialGUM: no camera light, no mic indicator). They turn them on with the call's buttons.
 * @param {{ startOff?: boolean }} options
 */
export function jitsiStartConfig({ startOff = false } = {}) {
	return {
		startWithAudioMuted: startOff,
		startWithVideoMuted: startOff,
		...(startOff ? { disableInitialGUM: true } : {}),
		prejoinPageEnabled: false,
		prejoinConfig: { enabled: false },
	}
}

/**
 * How a chat with someone opens (#2165, #2168, #2292).
 * - fromPeer: the other person walked up and started it; my page only follows.
 * - answer: I answer someone who came over (a walk-up ping), by my own action.
 * - approachedMuted: the server's word (`approached_muted` of open_encounter) on whether I join
 *   muted when I am the one approached: I'm on Be right back, or the check-in toggle is on and I'm
 *   not checked in. Not known yet: muted, the safe side.
 * @returns {{ callOff: boolean, backToAvailable: boolean }} callOff: my call starts with mic and
 *   camera off (I was approached, and approachedMuted); backToAvailable: my Away / Be right back
 *   status goes first, because I start or answer it myself (the server refuses a chat while I am away).
 */
export function encounterOpening({ fromPeer = false, answer = false, approachedMuted = true } = {}) {
	return { callOff: (fromPeer || answer) && approachedMuted, backToAvailable: !fromPeer }
}

// Buttons of the embedded call's Jitsi toolbar; Jitsi hides every button not listed. "desktop" is
// screen sharing: always there, for everyone (#2136). No "videoquality" (Jitsi's performance
// settings): our own quality button in the call's bar does that.
export const JITSI_TOOLBAR_BUTTONS = ["microphone", "camera", "desktop", "tileview", "hangup"]

/** Window name of the call: opening it again brings the same window back. */
export function encounterCallWindowName(video) {
	return `ophice-call-${String(video?.room || "").replace(/[^A-Za-z0-9_-]/g, "")}`
}

// --- The bubble with the embedded call (#2108): a slim top bar (own window, "Esc to close", #2135);
// below it the chat (with both chips) on the left and the video on the right. It is moved and
// resized freely within these rules:
// - the video between 16:9 (widest) and 1:1 (tallest); the chat takes the rest of the width
// - the chat at least 144px (half its old fixed width)
// - the line between chat and video can be dragged (#2135): a wider chat narrows the video down
//   to 1:1, not further
export const CALL_PAD = 16 // the video's inset, 8px on each side
export const CALL_BORDER = 1 // between chat and video
export const CALL_HEADER = 36 // the top bar (h-9), its border inside
export const CALL_CHAT_MIN = 144
// The chat column needs room for the two chips, a message and the text field.
export const CALL_MIN_H = 240
const SIDES = CALL_BORDER + CALL_PAD
const TOP = CALL_HEADER + CALL_PAD
// Tallest bubble for a width: a square video next to the smallest chat.
export const callMaxHeight = (w) => w - SIDES - CALL_CHAT_MIN + TOP
export const CALL_MIN_W = CALL_MIN_H - callMaxHeight(0)
// The old size: chat 288 and a 768 x 432 video.
export const CALL_DEFAULT = { w: 288 + SIDES + 768, h: TOP + 432 }

/**
 * The size shown for a wanted size, inside a stage of view.width x view.height. `size.chat` is the
 * chat width the user dragged to (#2135); without it the video takes all it may (16:9).
 * @returns {{ w: number, h: number, videoW: number, videoH: number, chatW: number }}
 */
export function callBox(size, view) {
	const vw = view?.width || Infinity
	const vh = view?.height || Infinity
	const w = Math.max(CALL_MIN_W, Math.min(vw, size?.w || CALL_DEFAULT.w))
	const h = Math.max(CALL_MIN_H, Math.min(vh, callMaxHeight(w), size?.h || CALL_DEFAULT.h))
	const videoH = h - TOP
	const room = w - SIDES - CALL_CHAT_MIN
	const wanted = Number.isFinite(size?.chat) ? w - SIDES - size.chat : Infinity
	// The wanted chat narrows the video, down to square (PM, 2026-11-25).
	const videoW = Math.max(videoH, Math.min(Math.round((videoH * 16) / 9), room, wanted))
	return { w, h, videoW, videoH, chatW: w - SIDES - videoW }
}

/**
 * Drag the line between chat and video (#2135): the chat width as shown after moving it by dx.
 * Stored as shown, so a drag past the 1:1 limit doesn't jump back later.
 */
export function splitCall(size, chatW, dx, view) {
	return callBox({ ...size, chat: Math.max(CALL_CHAT_MIN, chatW + dx) }, view).chatW
}

/**
 * Resize from an edge or corner: kind holds n, s, e and/or w. The opposite side stays put.
 * @param {{ left: number, top: number, w: number, h: number }} from  the box at the drag's start
 * @returns {{ left: number, top: number, w: number, h: number }}
 */
export function resizeCall(from, kind, dx, dy, view) {
	let w = from.w
	let h = from.h
	if (kind.includes("e")) w = from.w + dx
	if (kind.includes("w")) w = from.w - dx
	if (kind.includes("s")) h = from.h + dy
	if (kind.includes("n")) h = from.h - dy
	const maxW = kind.includes("w") ? from.left + from.w : view.width - from.left
	const maxH = kind.includes("n") ? from.top + from.h : view.height - from.top
	w = Math.max(CALL_MIN_W, Math.min(maxW, w))
	h = Math.max(CALL_MIN_H, Math.min(maxH, callMaxHeight(w), h))
	return {
		left: kind.includes("w") ? from.left + from.w - w : from.left,
		top: kind.includes("n") ? from.top + from.h - h : from.top,
		w,
		h,
	}
}

// --- Video quality of the embedded call (PM, 2026-11-25): it starts at 180p, Jitsi's lowest level
// that still shows video ("low bandwidth" below it turns video off). Jitsi may report others (2160).
export const QUALITY_LEVELS = [180, 360, 720]

/** The level a Jitsi value counts as: the highest one it reaches (2160 → 720, 0 → 180). */
export function qualityLevel(height) {
	return [...QUALITY_LEVELS].reverse().find((level) => height >= level) || QUALITY_LEVELS[0]
}

/** One level up; after the highest back to the lowest. */
export function nextQualityLevel(height) {
	const i = QUALITY_LEVELS.indexOf(qualityLevel(height))
	return QUALITY_LEVELS[(i + 1) % QUALITY_LEVELS.length]
}

/**
 * Keeps our quality and Jitsi's in step. Jitsi has no start setting for it and drops the command
 * right after joining, so start() sends it until Jitsi reports it back, a few times at most. Until
 * then Jitsi's own values are ignored; once the tries run out, its last value counts. After that
 * every value Jitsi reports counts (its own toolbar may change it).
 * @param {(height: number) => void} send  sets the quality in Jitsi
 * @param {(height: number) => void} onValue  the quality to show
 */
export function qualitySync(send, onValue, { start = QUALITY_LEVELS[0], tries = 5, every = 1500 } = {}) {
	let settled = false
	let timer = null
	let last = 0
	function settle(height) {
		settled = true
		clearTimeout(timer)
		if (height) onValue(height)
	}
	function attempt(left) {
		if (settled) return
		if (left <= 0) return settle(last)
		send(start)
		timer = setTimeout(() => attempt(left - 1), every)
	}
	return {
		start: () => attempt(tries),
		/** A value Jitsi reported (videoQualityChanged). */
		reported(height) {
			if (!height) return
			last = height
			if (settled || height === start) settle(height)
		},
		/** The user picked a level on our button. */
		choose(height) {
			settle(height)
			send(height)
		},
		stop: () => clearTimeout(timer),
	}
}

// Joining an area's call (#2445): the room comes from join_call. Below 500 the server said no
// (not inside, may not enter, no call); asking again changes nothing until I move.
const JOIN_RETRY_MS = [2000, 5000]

/**
 * What the page does after join_call failed.
 * @param {{ status?: number, exc_type?: string }} error  frappe-ui's call error
 * @param {number} attempt  how many automatic tries already failed before this one (0 = the first)
 * @returns {{ refused: boolean, retryIn: number }} refused: the server's answer, shown with a
 *   "Try again" button, no toast, no automatic retry; retryIn: ms until the next automatic try,
 *   0 = none (then also "Try again")
 */
export function joinCallFailure(error, attempt = 0) {
	const status = Number(error?.status) || 0
	const refused = (status >= 400 && status < 500) || ["PermissionError", "ValidationError", "DoesNotExistError"].includes(error?.exc_type)
	if (refused) return { refused: true, retryIn: 0 }
	return { refused: false, retryIn: JOIN_RETRY_MS[attempt] || 0 }
}
