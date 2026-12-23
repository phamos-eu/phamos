import { describe, expect, it } from "vitest"
import {
	atTile,
	canvasRect,
	chipPx,
	clamp,
	clampZoom,
	coverPlacement,
	DETAIL_TILE_PX,
	FAR_TILE_PX,
	detailLevel,
	dotPx,
	spaceImages,
	fillHeightTile,
	fitTile,
	fitZoom,
	follow,
	imagePlacement,
	isCutOff,
	miniChipPx,
	MY_CHIP_FACTOR,
	panBounds,
	rubber,
	snapHalf,
	ZOOM_FLOOR,
	ZOOM_MAX,
	zoomAround,
} from "./ophiceView.js"

describe("Ophice map camera (#2089)", () => {
	it("fits the whole grid into the view", () => {
		expect(fitTile(1032, 532, 40, 25)).toBe(20)
		expect(fitTile(0, 500, 40, 25)).toBe(0)
	})

	it("draws the standard view as long as the zoom shows 100 %", () => {
		expect(detailLevel(20, 0.997)).toBe("close")
		expect(detailLevel(20, 0.99)).toBe("middle")
	})

	it("places a chip in tiles, whatever the zoom: percent of its own box", () => {
		expect(atTile(3, 2.5)).toBe("translate(300%, 250%)")
		// A circle two tiles wide: the same spot is half as many of its own widths.
		expect(atTile(3, 2.5, 2)).toBe("translate(150%, 125%)")
	})

	it("fills the view's height with the whole map, never short of it", () => {
		expect(fillHeightTile(800, 25)).toBe(32)
		// 700 / 30 = 23.333…: rounded up to the next 1/64 px, so the map reaches the bottom edge
		expect(fillHeightTile(700, 30)).toBe(23.34375)
		expect(fillHeightTile(700, 30) * 30).toBeGreaterThanOrEqual(700)
		expect(fillHeightTile(40, 25, 8)).toBe(8)
		expect(fillHeightTile(0, 25)).toBe(0)
	})

	it("covers the grid with a wide or tall image, centred", () => {
		expect(coverPlacement(2, 40, 25)).toEqual({ left: -5, top: 0, width: 50, height: 25 })
		expect(coverPlacement(1, 40, 25)).toEqual({ left: 0, top: -7.5, width: 40, height: 40 })
		expect(imagePlacement({ fit: false, left: 2, top: -1, width: 30 }, 1.5, 40, 25)).toEqual({ left: 2, top: -1, width: 30, height: 20 })
	})

	it("makes the map the grid and the image together", () => {
		expect(canvasRect(40, 25, null)).toEqual({ x: 0, y: 0, w: 40, h: 25 })
		expect(canvasRect(40, 25, { left: -5, top: 2, width: 60, height: 30 })).toEqual({ x: -5, y: 0, w: 60, h: 32 })
	})

	it("centres a small map and keeps a big one inside its edges", () => {
		expect(panBounds(1000, 600)).toEqual({ min: 200, max: 200 })
		expect(panBounds(1000, 1600)).toEqual({ min: -616, max: 16 })
		expect(clamp(50, { min: -616, max: 16 })).toBe(16)
	})

	it("bounces past the edge with resistance, up to a cap", () => {
		expect(rubber(0)).toBe(0)
		expect(rubber(100)).toBeCloseTo(35)
		expect(rubber(-1000)).toBe(-80)
	})

	it("keeps the point under the cursor still while zooming", () => {
		const pan = zoomAround(100, 20, 40, 300)
		// The map point under x=300 was (300-100)/20 = 10 tiles; it is still under x=300.
		expect((300 - pan) / 40).toBe(10)
	})

	it("follows the chip only when it gets close to the edge", () => {
		expect(follow(0, 500, 1000, 200)).toBe(0)
		expect(follow(0, 900, 1000, 200)).toBe(-100)
		expect(follow(0, 50, 1000, 200)).toBe(150)
	})

	it("snaps to half tiles", () => {
		expect(snapHalf(3.26)).toBe(3.5)
		expect(snapHalf(3.2)).toBe(3)
	})
})

describe("isCutOff (#2096)", () => {
	it("is true only when the text is wider than the label", () => {
		expect(isCutOff({ scrollWidth: 140, clientWidth: 80 })).toBe(true)
		expect(isCutOff({ scrollWidth: 80, clientWidth: 80 })).toBe(false)
		expect(isCutOff({ scrollWidth: 81, clientWidth: 80 })).toBe(false) // sub-pixel rounding
		expect(isCutOff(null)).toBe(false)
	})
})

describe("Ophice zoom out to the whole world (#2431)", () => {
	it("clamps to a given minimum, 1 by default", () => {
		expect(clampZoom(0.5)).toBe(1)
		expect(clampZoom(0.5, 0.3)).toBe(0.5)
		expect(clampZoom(0.1, 0.3)).toBe(0.3)
		expect(clampZoom(9, 0.3)).toBe(ZOOM_MAX)
		expect(clampZoom("junk", 0.3)).toBe(1)
	})

	it("computes the zoom at which the whole map fits", () => {
		// 120 × 80 tiles in a 1440 × 900 window, zoom 1 = the height filled (900 / 80 = 11.25 px).
		const zoom = fitZoom(1440, 900, 120, 80, 11.25, 16)
		expect(zoom).toBeLessThan(1)
		expect(120 * 11.25 * zoom).toBeLessThanOrEqual(1440 - 32)
		expect(80 * 11.25 * zoom).toBeLessThanOrEqual(900 - 32)
		// A wide grid on a phone: the width decides.
		const phone = fitZoom(375, 812, 120, 80, 812 / 80, 16)
		expect(120 * (812 / 80) * phone).toBeLessThanOrEqual(375 - 32)
		// Never above the standard view, never below the floor, nothing to measure yet: 1.
		expect(fitZoom(4000, 4000, 10, 10, 20, 0)).toBe(1)
		expect(fitZoom(10, 10, 1000, 1000, 50, 0)).toBe(ZOOM_FLOOR)
		expect(fitZoom(0, 900, 120, 80, 11)).toBe(1)
	})

	it("draws the middle level only zoomed out past the standard view, with small tiles", () => {
		expect(detailLevel(DETAIL_TILE_PX - 1, 0.6)).toBe("middle")
		expect(detailLevel(FAR_TILE_PX, 0.3)).toBe("middle")
		expect(detailLevel(FAR_TILE_PX - 1, 0.2)).toBe("far")
		expect(detailLevel(DETAIL_TILE_PX, 0.6)).toBe("close")
		// Today's view with small tiles (a big grid in a small window) stays as it was.
		expect(detailLevel(12, 1)).toBe("close")
		expect(detailLevel(0, 0.5)).toBe("close")
	})
})

describe("spaceImages (#2433)", () => {
	const office = { name: "o", space_type: "Office", background_image: "/files/map.png" }
	it("draws a space's own image; the office keeps the map's; the rest shows the pattern", () => {
		const garden = { name: "g", space_type: "Team", background_image: "/files/garden.png" }
		const plain = { name: "p", space_type: "Personal", background_image: "" }
		expect(spaceImages([office, garden, plain]).map((s) => s.name)).toEqual(["g"])
		expect(spaceImages([plain])).toEqual([])
	})
})

describe("my own chip (#2431)", () => {
	// Also where a tile is so small that the others are drawn at their smallest size.
	it("is bigger than everyone else's at every zoom: on the map, as a dot and on the mini map", () => {
		expect(MY_CHIP_FACTOR).toBeGreaterThan(1.2)
		for (const tile of [2, 5, 8, 11, 18, 24, 48, 120]) {
			for (const px of [chipPx, dotPx, miniChipPx]) {
				expect(px(tile, true)).toBeCloseTo(px(tile) * MY_CHIP_FACTOR)
			}
		}
	})
	it("leaves everyone else as they were, and mine with its ring within the conversation circle", () => {
		expect([chipPx(50), dotPx(40), dotPx(4), miniChipPx(20), miniChipPx(3)]).toEqual([40, 22, 6, 18, 7])
		// The ring adds 7 px on each side of the 40 px avatar; the circle is 2 tiles wide (#2056).
		expect(chipPx(50, true) * (54 / 40)).toBeLessThan(2 * 50)
	})
})
