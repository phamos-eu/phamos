import { describe, expect, it } from "vitest"
import { BLOCK_COLS, BLOCKS, blockAt, circleBlocks, decode, insideBlocks, landBlocks, landShows } from "./fog.js"

describe("fog of war (#2090)", () => {
	it("reads the server's hex number: bit 0 is the top left block", () => {
		const cleared = decode((1n | (1n << 61n)).toString(16))
		expect([...cleared.keys()].filter((b) => cleared[b])).toEqual([0, 61])
		expect(decode("").some(Boolean)).toBe(false)
		expect(decode("not hex").some(Boolean)).toBe(false)
		expect(decode("f".repeat(700)).length).toBe(BLOCKS)
	})

	it("clears the ground around a chip, never nothing, and stays on the map", () => {
		const blocks = circleBlocks(20, 20, 5)
		expect(blocks).toContain(blockAt(20.5, 20.5))
		expect(blocks).toContain(blockAt(16.5, 20.5))
		expect(blocks).not.toContain(blockAt(28, 20))
		expect(circleBlocks(0, 0, 5).every((b) => b >= 0 && b < BLOCKS)).toBe(true)
		expect(circleBlocks(119, 79, 5).every((b) => b >= 0 && b < BLOCKS)).toBe(true)
	})

	it("a new space covers only the blocks wholly inside it", () => {
		expect(insideBlocks({ x: 1, y: 0, width: 5, height: 4 })).toEqual([1, 2, BLOCK_COLS + 1, BLOCK_COLS + 2])
		expect(insideBlocks({ x: 1, y: 1, width: 2, height: 2 })).toEqual([0, 1, BLOCK_COLS, BLOCK_COLS + 1])
	})

	it("a place shows once any of its ground is clear", () => {
		const space = { x: 10, y: 6, width: 4, height: 4 }
		expect(landBlocks(space)).toEqual([3, 4].flatMap((row) => [5, 6].map((col) => row * BLOCK_COLS + col)))
		const cleared = decode("")
		expect(landShows(cleared, space)).toBe(false)
		cleared[4 * BLOCK_COLS + 6] = 1
		expect(landShows(cleared, space)).toBe(true)
	})
})
