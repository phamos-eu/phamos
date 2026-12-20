// The meeting view's fixed places (#2061, #2091, #2414): the chat top left, the map bottom left,
// the call big on the right; a double click swaps map and call. Measured from the window's edge
// (#2447): the map is full-window, so no sidebar width goes in. `right` keeps room for the
// folded sidebar strip, a constant, so folding or unfolding the sidebar moves nothing.

/**
 * @param {{width:number, height:number}} view  the window (the map's stage)
 * @param {{leftW:number, cols:number, rows:number, mapBig:boolean, pad:number, right?:number}} opts
 * @returns {{chat, map, video}}  rects {left, top, width, height} in window px
 */
export function meetingPlaces(view, { leftW, cols, rows, mapBig, pad, right = 0 }) {
	const mapH = Math.round(Math.min(view.height * 0.45, (leftW * rows) / cols))
	const at = (left, top, width, height) => ({ left, top, width, height })
	const small = at(pad, view.height - pad - mapH, leftW, mapH)
	const big = at(pad * 2 + leftW, pad, view.width - pad * 3 - leftW - right, view.height - pad * 2)
	return {
		chat: at(pad, pad, leftW, view.height - pad * 3 - mapH),
		map: mapBig ? big : small,
		video: mapBig ? small : big,
	}
}
