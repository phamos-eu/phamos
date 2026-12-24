// The sizes of the floating menus, without Vue.

/** The sizes a meeting starts with: open menus would lie over the video, whose place ends at the
    strips. Folded ones stay folded. */
export function meetingSizes(sizes) {
	return Object.fromEntries(Object.entries(sizes).map(([name, size]) => [name, size === "open" ? "strip" : size]))
}
