// Phriend's size (#2592): a factor of the normal 64 × 76 px. Pure helpers, used by ball.js.

export const WIDTH = 64;
export const HEIGHT = 76;
const MIN_SCALE = 40 / WIDTH;
const MAX_SCALE = 160 / WIDTH;
// One wheel event counts this much at most, so a mouse notch (100 or more) is a step and not a jump.
const MAX_DELTA = 50;
const SPEED = 0.004;
const LINE_PX = 16;

export function clamp_scale(scale) {
	return Math.max(MIN_SCALE, Math.min(MAX_SCALE, scale));
}

/** The remembered size; 1 (normal) for none or a broken value. */
export function parse_scale(stored) {
	const scale = parseFloat(stored);
	return scale > 0 ? clamp_scale(scale) : 1;
}

/** A trackpad pinch arrives as ctrl + wheel, in Chrome, Edge and Firefox. */
export function is_zoom_wheel(event) {
	return !!(event.ctrlKey || event.metaKey);
}

/** The size after one wheel event: up (or fingers apart) is bigger. */
export function wheel_scale(scale, event) {
	const delta = event.deltaMode ? event.deltaY * LINE_PX : event.deltaY;
	const step = Math.max(-MAX_DELTA, Math.min(MAX_DELTA, delta));
	return clamp_scale(scale * Math.exp(-step * SPEED));
}
