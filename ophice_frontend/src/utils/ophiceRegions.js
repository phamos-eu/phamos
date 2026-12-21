// Regions (#2432): the server cuts the map into squares of `size` tiles. The page tells it which
// tiles it shows; it gets the areas and chips of those regions plus one around them (`loaded`,
// [rx0, ry0, rx1, ry1], both ends included), and moves only from there.

/** The tiles the view shows: {x0, y0, x1, y1}, from the camera's pan, origin and tile (px). */
export function visibleTiles({ pan, origin, tile, width, height }) {
	if (!tile || !width || !height) return null
	const left = -(pan.x + origin.x) / tile
	const top = -(pan.y + origin.y) / tile
	return { x0: left, y0: top, x1: left + width / tile, y1: top + height / tile }
}

/** The regions the tiles lie in, [rx0, ry0, rx1, ry1] (no margin). */
export function regionsOf(tiles, size) {
	const at = (v) => Math.floor(Math.max(0, v) / size)
	return [at(tiles.x0), at(tiles.y0), at(tiles.x1), at(tiles.y1)]
}

/** The view still lies inside what was loaded: nothing to ask for. Beyond the grid's last region
 *  there is nothing to load, so a view reaching past the edge counts as inside. */
export function covered(loaded, tiles, size, cols, rows) {
	if (!loaded || !tiles) return false
	const [rx0, ry0, rx1, ry1] = regionsOf(tiles, size)
	const lastX = Math.floor((cols - 1) / size)
	const lastY = Math.floor((rows - 1) / size)
	return (
		rx0 >= loaded[0] &&
		ry0 >= loaded[1] &&
		Math.min(rx1, lastX) <= loaded[2] &&
		Math.min(ry1, lastY) <= loaded[3]
	)
}

/** A chip at x, y lies in the loaded regions: the server sends its moves. */
export function inLoaded(loaded, x, y, size) {
	if (!loaded) return true
	const [rx, ry] = [Math.floor(Math.max(0, x) / size), Math.floor(Math.max(0, y) / size)]
	return rx >= loaded[0] && rx <= loaded[2] && ry >= loaded[1] && ry <= loaded[3]
}
