// Where Phriend stands on the map until someone drags it (#2559): at the bottom, left of the menus.
const EDGE = 24
const BALL_PX = 64
// Kept free at the left for the zoom card, which sits in the other bottom corner.
const ZOOM_CARD_PX = 150

/**
 * @param {number} menusCover  what the menus at the right cover, in px from the window's edge
 * @param {number} width  the window's width
 * @returns {{right: number, bottom: number}}  px from the window's edges
 */
export function phriendStart(menusCover, width) {
	const right = menusCover + EDGE
	// A menu opened on a phone leaves no room beside it: then the corner, below the menus.
	const fits = width - right - BALL_PX >= ZOOM_CARD_PX
	return { right: fits ? right : EDGE, bottom: EDGE }
}
