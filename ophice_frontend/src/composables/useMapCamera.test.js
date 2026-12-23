import { describe, expect, it } from "vitest"
import { ref } from "vue"
import { useMapCamera } from "./useMapCamera.js"

// The view is 400×400 px at the page's top left; the grid 20×20 tiles, so 20 px a tile at zoom 1.
const box = { getBoundingClientRect: () => ({ left: 0, top: 0 }), setPointerCapture() {} }

function camera() {
	const cam = useMapCamera({ view: { width: 400, height: 400 }, grid: () => ({ cols: 20, rows: 20 }), image: () => null, storageKey: "test", pad: 0 })
	cam.place()
	return cam
}

const touch = (id, x, y) => ({ pointerId: id, pointerType: "touch", button: 0, clientX: x, clientY: y, currentTarget: box })

describe("Ophice map pinch zoom (#2213)", () => {
	it("zooms in when two fingers move apart, around the point between them", () => {
		// Zoomed in a little first, so the map has room to move under the fingers.
		const cam = camera()
		cam.setZoom(1.5)
		const before = cam.toView(10, 10)
		cam.onPointerDown(touch(1, 150, 200))
		cam.onPointerDown(touch(2, 250, 200))
		cam.onPointerMove(touch(1, 100, 200))
		cam.onPointerMove(touch(2, 300, 200))
		expect(cam.zoom.value).toBe(3)
		// The grid point under the fingers' middle stays under it.
		const after = cam.toView(10, 10)
		expect(after.x).toBeCloseTo(before.x)
		expect(after.y).toBeCloseTo(before.y)
		expect(cam.dragging.value).toBe(true)
	})

	it("zooms out when the fingers move together", () => {
		const cam = camera()
		cam.setZoom(2)
		cam.onPointerDown(touch(1, 100, 200))
		cam.onPointerDown(touch(2, 300, 200))
		cam.onPointerMove(touch(2, 200, 200))
		expect(cam.zoom.value).toBe(1)
	})

	it("goes on as a one-finger drag when a finger lifts, without a jump", () => {
		const cam = camera()
		cam.onPointerDown(touch(1, 150, 200))
		cam.onPointerDown(touch(2, 250, 200))
		cam.onPointerMove(touch(1, 100, 200))
		cam.onPointerMove(touch(2, 300, 200))
		cam.onPointerUp(touch(2, 300, 200))
		const pan = { ...cam.pan }
		expect(cam.dragging.value).toBe(true)
		cam.onPointerMove(touch(1, 80, 190))
		expect(cam.pan.x).toBeCloseTo(pan.x - 20)
		expect(cam.pan.y).toBeCloseTo(pan.y - 10)
		cam.onPointerUp(touch(1, 80, 190))
		expect(cam.dragging.value).toBe(false)
	})

	it("swallows the click that ends a pinch", () => {
		const cam = camera()
		cam.onPointerDown(touch(1, 150, 200))
		cam.onPointerDown(touch(2, 250, 200))
		cam.onPointerUp(touch(1, 150, 200))
		cam.onPointerUp(touch(2, 250, 200))
		let stopped = false
		cam.onClickCapture({ stopPropagation: () => (stopped = true), preventDefault() {} })
		expect(stopped).toBe(true)
	})

	it("still pans with one mouse drag", () => {
		const cam = camera()
		cam.setZoom(2)
		const pan = { ...cam.pan }
		const mouse = (x, y) => ({ pointerId: 1, pointerType: "mouse", button: 0, clientX: x, clientY: y, currentTarget: box })
		cam.onPointerDown(mouse(200, 200))
		cam.onPointerMove(mouse(230, 220))
		expect(cam.pan.x).toBeCloseTo(pan.x + 30)
		expect(cam.pan.y).toBeCloseTo(pan.y + 20)
		cam.onPointerUp(mouse(230, 220))
		expect(cam.dragging.value).toBe(false)
	})
})

describe("Ophice map pinch with more fingers and chips (#2213 review)", () => {
	it("ignores a third finger, and lifting it changes nothing", () => {
		const cam = camera()
		cam.setZoom(1.5)
		cam.onPointerDown({ ...touch(1, 150, 200), isPrimary: true })
		cam.onPointerDown(touch(2, 250, 200))
		cam.onPointerDown(touch(3, 50, 50))
		cam.onPointerMove(touch(3, 10, 10))
		expect(cam.zoom.value).toBe(1.5)
		cam.onPointerUp(touch(3, 10, 10))
		cam.onPointerMove(touch(2, 350, 200))
		expect(cam.zoom.value).toBe(3)
	})

	it("ends the drag when the last pinch finger lifts, even with a third finger still down", () => {
		const cam = camera()
		cam.onPointerDown({ ...touch(1, 150, 200), isPrimary: true })
		cam.onPointerDown(touch(2, 250, 200))
		cam.onPointerDown(touch(3, 50, 50))
		cam.onPointerUp(touch(2, 250, 200))
		cam.onPointerUp(touch(1, 150, 200))
		expect(cam.dragging.value).toBe(false)
	})

	it("pinches with a first finger noted on a chip; that finger alone does not pan", () => {
		const cam = camera()
		cam.setZoom(1.5)
		const pan = { ...cam.pan }
		cam.onPointerDown({ ...touch(1, 150, 200), isPrimary: true }, { pan: false })
		cam.onPointerMove(touch(1, 120, 200))
		expect(cam.pan).toEqual(pan)
		cam.onPointerUp(touch(1, 120, 200))
		expect(cam.dragging.value).toBe(false)
		cam.onPointerDown({ ...touch(1, 150, 200), isPrimary: true }, { pan: false })
		cam.onPointerDown(touch(2, 250, 200))
		cam.onPointerMove(touch(2, 300, 200))
		expect(cam.zoom.value).toBe(2.25)
	})

	it("drops a touch that never ended when a new gesture starts", () => {
		const cam = camera()
		cam.onPointerDown({ ...touch(1, 150, 200), isPrimary: true })
		// no pointerup or pointercancel for finger 1
		cam.onPointerDown({ ...touch(5, 100, 100), isPrimary: true })
		expect(cam.isPressed()).toBe(true)
		cam.onPointerUp(touch(5, 100, 100))
		expect(cam.isPressed()).toBe(false)
	})
})

describe("Ophice map: a touch on a chip (#2213, review of !1372)", () => {
	it("never pans from a chip on a primary touch, even after a touch that never ended", () => {
		const cam = camera()
		cam.setZoom(1.5)
		// An earlier touch on a chip lost its pointerup (the chip opened a menu).
		cam.onChipPointerDown({ ...touch(1, 150, 200), isPrimary: true })
		const pan = { ...cam.pan }
		cam.onChipPointerDown({ ...touch(2, 150, 200), isPrimary: true })
		cam.onPointerMove(touch(2, 100, 150))
		expect(cam.pan).toEqual(pan)
		expect(cam.dragging.value).toBe(false)
	})

	it("joins a pinch as the second finger", () => {
		const cam = camera()
		cam.setZoom(1.5)
		cam.onPointerDown({ ...touch(1, 150, 200), isPrimary: true })
		cam.onChipPointerDown({ ...touch(2, 250, 200), isPrimary: false })
		cam.onPointerMove(touch(2, 300, 200))
		expect(cam.zoom.value).toBe(2.25)
	})

	it("ignores a mouse press on a chip", () => {
		const cam = camera()
		cam.onChipPointerDown({ pointerId: 1, pointerType: "mouse", button: 0, clientX: 0, clientY: 0, currentTarget: box })
		expect(cam.isPressed()).toBe(false)
	})
})

describe("Ophice big map zooms out to the whole world (#2431)", () => {
	// A 120 × 80 grid, 1440 × 900 window, zoom 1 = the map's height fills the window.
	function bigMap(stored) {
		const store = new Map(stored === undefined ? [] : [["big", String(stored)]])
		globalThis.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) }
		const cam = useMapCamera({
			view: { width: 1440, height: 900 },
			grid: () => ({ cols: 120, rows: 80 }),
			image: () => null,
			storageKey: "big",
			minTile: 8,
			floorTile: 2,
			fillHeight: true,
			fitWorld: true,
		})
		cam.place()
		return { cam, store }
	}

	it("zooms out until the whole grid fits the window, not further", () => {
		const { cam } = bigMap()
		expect(cam.zoom.value).toBe(1)
		cam.setZoom(0.01)
		expect(cam.zoom.value).toBe(cam.minZoom.value)
		expect(cam.zoom.value).toBeLessThan(1)
		expect(cam.size.value.width).toBeLessThanOrEqual(1440)
		expect(cam.size.value.height).toBeLessThanOrEqual(900)
	})

	it("opens a zoom remembered before the release unchanged", () => {
		const { cam } = bigMap(1.5)
		expect(cam.zoom.value).toBe(1.5)
	})

	it("keeps a remembered zoom-out within what this window allows", () => {
		const { cam } = bigMap(0.06)
		expect(cam.zoom.value).toBe(cam.minZoom.value)
	})

	it("keeps the standard view's smallest tile in a short window", () => {
		globalThis.localStorage = { getItem: () => null, setItem() {} }
		const cam = useMapCamera({
			view: { width: 800, height: 300 },
			grid: () => ({ cols: 120, rows: 80 }),
			image: () => null,
			storageKey: "short",
			minTile: 8,
			floorTile: 2,
			fillHeight: true,
			fitWorld: true,
		})
		expect(cam.tile.value).toBe(8)
		cam.setZoom(0.01)
		expect(cam.tile.value).toBeLessThan(8)
		expect(cam.tile.value).toBeGreaterThanOrEqual(2)
	})

	it("a camera without fitWorld stops at 1, as before", () => {
		const cam = camera()
		cam.setZoom(0.4)
		expect(cam.zoom.value).toBe(1)
	})
})

// Cards cover parts of the full-window map (#2449): centring uses the visible part.
describe("Ophice camera insets (#2449)", () => {
	function zoomedCamera(insets) {
		const cam = useMapCamera({
			view: { width: 400, height: 400 },
			grid: () => ({ cols: 20, rows: 20 }),
			image: () => null,
			storageKey: "test-insets",
			pad: 0,
			insets: () => insets,
		})
		cam.place()
		// Zoomed in, so the map is bigger than the view and the pan is not held by its edges.
		cam.setZoom(3)
		return cam
	}

	it("centres a point in the middle of the visible part", () => {
		const insets = { left: 0, right: 100, top: 40, bottom: 0 }
		const cam = zoomedCamera(insets)
		cam.centerOn(10, 10)
		const at = cam.toView(10, 10)
		// Visible: x 0–300, y 40–400.
		expect(at.x).toBeCloseTo(150)
		expect(at.y).toBeCloseTo(220)
	})

	it("does not move the map when the insets change alone", () => {
		const insets = { left: 0, right: 0, top: 0, bottom: 0 }
		const cam = zoomedCamera(insets)
		cam.centerOn(10, 10)
		const before = { ...cam.pan }
		insets.right = 288
		insets.left = 76
		expect({ ...cam.pan }).toEqual(before)
		// Only the next centring uses them.
		cam.centerOn(10, 10)
		expect(cam.toView(10, 10).x).toBeCloseTo(76 + (400 - 76 - 288) / 2)
	})

	it("keeps my chip out from under a card while following it", () => {
		const insets = { left: 0, right: 150, top: 0, bottom: 0 }
		const cam = zoomedCamera(insets)
		cam.centerOn(10, 10)
		// Walk right until the chip would be under the card.
		cam.followChip(13, 10)
		const at = cam.toView(13.5, 10.5)
		expect(at.x).toBeLessThanOrEqual(400 - 150 - (400 - 150) * 0.2 + 0.01)
	})

	it("pans edge to edge: the bounds ignore the insets", () => {
		const cam = zoomedCamera({ left: 0, right: 200, top: 0, bottom: 0 })
		cam.centerOn(19.9, 10)
		// The map's right edge may reach the window's right edge, not the card's.
		expect(cam.pan.x + cam.size.value.width).toBeCloseTo(400)
	})
})

describe("Ophice camera on a map that grows (#2437)", () => {
	it("reaches a spot beyond the grid once the grid includes it", () => {
		const spot = ref(null)
		const cam = useMapCamera({
			view: { width: 400, height: 400 },
			grid: () => ({ cols: Math.max(20, spot.value?.cols || 0), rows: 20 }),
			image: () => null,
			storageKey: "test-claim",
			fillHeight: true,
			pad: 0,
		})
		cam.place()
		cam.place(25, 4)
		expect(cam.toView(25, 4).x).toBeGreaterThan(400)
		spot.value = { cols: 30 }
		cam.place(25, 4)
		expect(cam.toView(25, 4).x).toBeLessThan(400)
	})
})

// The map starts moving well before the edge, so I see where I am heading.
describe("Ophice camera look-ahead (#2449)", () => {
	// 60 px a tile in a 400 px view.
	function zoomedCamera() {
		const cam = useMapCamera({ view: { width: 400, height: 400 }, grid: () => ({ cols: 20, rows: 20 }), image: () => null, storageKey: "test-ahead", pad: 0 })
		cam.place()
		cam.setZoom(3)
		cam.centerOn(10, 10)
		return cam
	}
	const walk = (cam, from, to, step) => {
		for (let x = from; step > 0 ? x <= to : x >= to; x += step) cam.followChip(x, 9.5)
	}

	it("keeps more than a third of the view ahead of a walking chip, in both directions", () => {
		const right = zoomedCamera()
		walk(right, 9.5, 14, 0.1)
		expect(right.toView(14.5, 10).x).toBeLessThan(400 * 0.67)
		const left = zoomedCamera()
		walk(left, 9.5, 5, -0.1)
		expect(left.toView(5.5, 10).x).toBeGreaterThan(400 * 0.33)
	})

	it("stays still while the chip moves around the middle", () => {
		const cam = zoomedCamera()
		const before = { ...cam.pan }
		cam.followChip(10, 9.5)
		expect({ ...cam.pan }).toEqual(before)
	})

	it("glides instead of jumping when the chip is off the middle, away from the edge", () => {
		const cam = zoomedCamera()
		// Looked around by hand: my chip now sits 100 px right of the middle.
		cam.panBy(100, 0)
		const before = cam.pan.x
		cam.followChip(9.5, 9.5)
		expect(before - cam.pan.x).toBeGreaterThan(0)
		expect(before - cam.pan.x).toBeLessThan(20)
	})

	it("moves as far in one long frame as in two short ones, so the chip does not jitter", () => {
		const one = zoomedCamera()
		const two = zoomedCamera()
		one.panBy(100, 0)
		two.panBy(100, 0)
		one.followChip(9.5, 9.5, { dt: 1 / 30 })
		two.followChip(9.5, 9.5, { dt: 1 / 60 })
		two.followChip(9.5, 9.5, { dt: 1 / 60 })
		expect(one.pan.x).toBeCloseTo(two.pan.x)
	})
})

describe("Ophice smooth zoom (#2431)", () => {
	const wheel = (deltaY) => ({
		ctrlKey: true,
		deltaY,
		deltaMode: 0,
		clientX: 200,
		clientY: 200,
		currentTarget: { getBoundingClientRect: () => ({ left: 0, top: 0 }) },
	})

	it("zooms with every small step of a trackpad pinch", () => {
		const cam = camera()
		cam.onWheel(wheel(-1.5))
		expect(cam.zoom.value).toBeGreaterThan(1)
		for (let i = 0; i < 29; i++) cam.onWheel(wheel(-1.5))
		// As far as one step of the same length.
		expect(cam.zoom.value).toBeCloseTo(Math.exp(45 * 0.0025))
	})

	it("draws tiles in whole 1/64 px, as browsers lay them out", () => {
		const cam = camera()
		cam.onWheel(wheel(-37))
		expect(Number.isInteger(cam.tile.value * 64)).toBe(true)
	})

	it("stops springing back from an edge when a zoom starts", () => {
		const cam = camera()
		cam.panBy(500, 0)
		cam.springBack()
		expect(cam.springing.value).toBe(true)
		cam.onWheel(wheel(-20))
		expect(cam.springing.value).toBe(false)
	})
})
