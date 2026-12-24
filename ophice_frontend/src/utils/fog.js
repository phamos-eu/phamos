// Fog of war (#2090): which ground is clear, in blocks of 2 x 2 tiles. Pure maths, no DOM. The same
// numbers and rules as phamos/api/ophice_fog.py, which stores what a person has cleared.

export const BLOCK = 2
export const BLOCK_COLS = 60
export const BLOCK_ROWS = 40
export const BLOCKS = BLOCK_COLS * BLOCK_ROWS

/** The server's hex number (bit = block) as one byte per block: 1 = clear. */
export function decode(hex) {
	const cleared = new Uint8Array(BLOCKS)
	const digits = /^[0-9a-f]+$/i.test(hex || "") ? hex : ""
	for (let i = 0; i < digits.length; i++) {
		const value = parseInt(digits[digits.length - 1 - i], 16)
		for (let bit = 0; bit < 4; bit++) {
			const block = i * 4 + bit
			if (value & (1 << bit) && block < BLOCKS) cleared[block] = 1
		}
	}
	return cleared
}

const clamp = (value, max) => Math.max(0, Math.min(max, value))

/** The block under a point (tiles); a point off the grid counts as the nearest block. */
export function blockAt(px, py) {
	return clamp(Math.floor(py / BLOCK), BLOCK_ROWS - 1) * BLOCK_COLS + clamp(Math.floor(px / BLOCK), BLOCK_COLS - 1)
}

/** The blocks whose middle lies within `radius` tiles of a chip at x, y (its middle), and its own. */
export function circleBlocks(x, y, radius) {
	const cx = x + 0.5
	const cy = y + 0.5
	const blocks = new Set([blockAt(cx, cy)])
	for (let row = clamp(Math.floor((cy - radius) / BLOCK), BLOCK_ROWS); row <= Math.min(BLOCK_ROWS - 1, Math.floor((cy + radius) / BLOCK)); row++) {
		for (let col = clamp(Math.floor((cx - radius) / BLOCK), BLOCK_COLS); col <= Math.min(BLOCK_COLS - 1, Math.floor((cx + radius) / BLOCK)); col++) {
			if (Math.hypot((col + 0.5) * BLOCK - cx, (row + 0.5) * BLOCK - cy) <= radius) blocks.add(row * BLOCK_COLS + col)
		}
	}
	return [...blocks]
}

/** The blocks a rectangle ({x, y, width, height} in tiles) touches. */
export function landBlocks({ x, y, width, height }) {
	const blocks = []
	for (let row = Math.max(0, Math.floor(y / BLOCK)); row < Math.min(BLOCK_ROWS, Math.ceil((y + height) / BLOCK)); row++) {
		for (let col = Math.max(0, Math.floor(x / BLOCK)); col < Math.min(BLOCK_COLS, Math.ceil((x + width) / BLOCK)); col++) {
			blocks.push(row * BLOCK_COLS + col)
		}
	}
	return blocks
}

/** The blocks that lie wholly inside a rectangle; one too small for that: those it touches. */
export function insideBlocks(rect) {
	const { x, y, width, height } = rect
	const blocks = []
	for (let row = Math.max(0, Math.ceil(y / BLOCK)); row < Math.min(BLOCK_ROWS, Math.floor((y + height) / BLOCK)); row++) {
		for (let col = Math.max(0, Math.ceil(x / BLOCK)); col < Math.min(BLOCK_COLS, Math.floor((x + width) / BLOCK)); col++) {
			blocks.push(row * BLOCK_COLS + col)
		}
	}
	return blocks.length ? blocks : landBlocks(rect)
}

/** Any of this rectangle is clear: then it is drawn (the fog still covers the rest of it). */
export function landShows(cleared, rect) {
	return landBlocks(rect).some((block) => cleared[block])
}
