// The sizes of the map's menus (#2563), without Vue: open, or folded to one icon.

/**
 * The stored sizes, by menu, over the `defaults`. A menu left as the compact strip of icons, which is
 * gone, is folded: it took little room, so it does not open over the map by itself.
 */
export function menuSizesFrom(stored, defaults) {
	const known = { icon: "icon", strip: "icon", open: "open" }
	return Object.fromEntries(Object.entries(defaults).map(([name, size]) => [name, known[stored?.[name]] || size]))
}
