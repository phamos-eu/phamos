// The 1:1 chat's size without the call (#2414): one for every 1:1 chat, remembered in this browser.
// The bubble resizes itself; the map reads the same size to place it next to the two chips.

export const BUBBLE_SIZE_KEY = "phamos_ophice_bubble_size"
export const BUBBLE_MIN_SIZE = { width: 220, height: 140 }
export const BUBBLE_MAX_SIZE = { width: 720, height: 720 }

/** The size dragged to, within the limits, or null (never resized: 18rem wide, as high as needed). */
export function readBubbleSize(storage = globalThis.localStorage) {
	try {
		const s = JSON.parse(storage?.getItem(BUBBLE_SIZE_KEY) || "null")
		return s && Number.isFinite(s.width) && Number.isFinite(s.height) ? fitBubbleSize(s) : null
	} catch {
		return null
	}
}

/** Within the limits, in whole px. */
export function fitBubbleSize({ width, height }) {
	const fit = (value, key) => Math.round(Math.max(BUBBLE_MIN_SIZE[key], Math.min(BUBBLE_MAX_SIZE[key], value)))
	return { width: fit(width, "width"), height: fit(height, "height") }
}
