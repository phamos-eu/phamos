// Where Phriend stands while its report dialog is open (#2617): beside the dialog, so neither
// covers the other. Pure, used by ball.js.

const GAP = 12;

export function overlaps(a, b) {
	return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
}

/**
 * @param {{width: number, height: number}} ball
 * @param {{left: number, top: number, right: number, bottom: number}} panel
 * @param {{width: number, height: number}} view  the window
 * @returns {{left: number, top: number}}
 */
export function spot_beside(ball, panel, view) {
	const low = Math.max(GAP, Math.min(view.height - ball.height - GAP, panel.bottom - ball.height));
	if (view.width - panel.right >= ball.width + GAP) return { left: panel.right + GAP / 2, top: low };
	if (panel.left >= ball.width + GAP) return { left: panel.left - ball.width - GAP / 2, top: low };
	const right = Math.min(view.width - GAP, panel.right) - ball.width;
	if (view.height - panel.bottom >= ball.height + GAP) return { left: right, top: panel.bottom + GAP / 2 };
	if (panel.top >= ball.height + GAP) return { left: right, top: panel.top - ball.height - GAP / 2 };
	// no room anywhere: at the right edge, between the dialog's header and its buttons
	return { left: view.width - ball.width, top: (panel.top + panel.bottom - ball.height) / 2 };
}
