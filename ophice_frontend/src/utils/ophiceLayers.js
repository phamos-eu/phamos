// One layer order for Ophice (#2447). `main.css` defines a CSS variable per layer
// (`--ophice-z-<name>`) and a class (`ophice-z-<name>`); every floating thing on the page takes its
// z-index from there, so nothing is "z-[61]" any more. A step (1–9) orders things within a layer.
//
//   map           viewport, canvas, chips, areas, flags
//   map-overlay   bubbles, edge markers, hints
//   cards         sidebar, chat, status menu, zoom, notices
//   cockpit       the cockpit frame
//   over-cockpit  mini map, meeting window and chat over a cockpit, menus
//   top           grab layer, dialogs
export const LAYERS = Object.freeze([
	["map", 0],
	["map-overlay", 20],
	["cards", 40],
	["cockpit", 50],
	["over-cockpit", 60],
	["top", 80],
])

const NAMES = new Set(LAYERS.map(([name]) => name))

/** The z-index of a layer, optionally a few steps up within it, as a CSS value. */
export function layer(name, step = 0) {
	if (!NAMES.has(name)) throw new Error(`Unknown Ophice layer: ${name}`)
	if (!Number.isInteger(step) || step < -9 || step > 9) throw new Error(`Layer step out of range: ${step}`)
	return step ? `calc(var(--ophice-z-${name}) + ${step})` : `var(--ophice-z-${name})`
}
