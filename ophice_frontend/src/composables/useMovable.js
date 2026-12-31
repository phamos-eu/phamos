// Drag a card over the map by its handle and keep it there (PM, 2026-12-23): the menus and the
// dialog of several people. Remembered in this browser; a double click on the handle puts it back.
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue"
import { resizedBox } from "@spa/utils/windowBox.js"
import { DRAG_FROM_PX, parsePlace, parseSize, PLACE_MARGIN, placeOf, placeStyle, sizeStyle } from "../utils/windowPlace.js"

/**
 * @param {string} key  localStorage key
 * @param {import("vue").Ref<HTMLElement>} box  the card; it sits absolute in the map when moved
 * @param {{onMoved?: () => void, fixed?: boolean}} options  onMoved: after a drag or a reset;
 *   fixed: the card is placed in the window, not in the map (it can lie over a cockpit);
 *   resizable: { width, height, min: { width, height } }, its first and smallest size (#2481). Give
 *   `startResize` to WindowEdges.vue;
 *   home: where it sits until it is moved, as `placeOf` returns it, with a `height` if it has less room
 *   there. Without: where its own CSS puts it
 */
export function useMovable(key, box, { onMoved = () => {}, fixed = false, resizable = null, home = null } = {}) {
	const sizeKey = `${key}_size`
	const place = ref(read(key, parsePlace))
	const chosen = ref(resizable && (read(sizeKey, parseSize) || { width: resizable.width, height: resizable.height }))
	const dragging = ref(false)
	const size = reactive({ width: 0, height: 0 })
	let grab = null
	let observer = null
	// A drag that started on a button ends with a click on it: that one is not a click.
	let swallow = false

	function read(name, parse) {
		try {
			return parse(localStorage.getItem(name))
		} catch {
			return null
		}
	}
	function store() {
		try {
			if (place.value) localStorage.setItem(key, JSON.stringify(place.value))
			else localStorage.removeItem(key)
			if (resizable) localStorage.setItem(sizeKey, JSON.stringify(chosen.value))
		} catch {
			// private window: back in its place after a reload
		}
	}

	/** The CSS of a moved card; null while it sits in its own place. A resizable one has its size here. */
	const style = computed(() => {
		const at = place.value || home
		const placed = at && { position: fixed ? "fixed" : "absolute", ...placeStyle(at, size) }
		return resizable ? { ...sizeStyle({ ...chosen.value, height: at?.height || chosen.value.height }), ...placed } : placed
	})

	/** pointerdown on the handle. `onButton`: the handle is a button itself (the folded icon). */
	function start(event, { onButton = false } = {}) {
		swallow = false
		if (event.button !== 0 || (!onButton && event.target.closest("button, a, input"))) return
		const room = roomOf()
		if (!room) return
		const card = box.value.getBoundingClientRect()
		grab = { x: event.clientX, y: event.clientY, left: card.left - room.left, top: card.top - room.top }
		window.addEventListener("pointermove", move)
		window.addEventListener("pointerup", end)
		window.addEventListener("pointercancel", end)
	}
	function move(event) {
		const [dx, dy] = [event.clientX - grab.x, event.clientY - grab.y]
		if (!dragging.value && Math.hypot(dx, dy) < DRAG_FROM_PX) return
		dragging.value = true
		const room = roomOf()
		if (!room) return
		// dragged out of a home with less room: it keeps the height it has under the pointer
		if (!place.value && home?.height) chosen.value = { ...chosen.value, height: home.height }
		place.value = placeOf(
			{ left: grab.left + dx, top: grab.top + dy, width: box.value.offsetWidth, height: box.value.offsetHeight },
			{ width: room.width, height: room.height }
		)
	}
	function end() {
		window.removeEventListener("pointermove", move)
		window.removeEventListener("pointerup", end)
		window.removeEventListener("pointercancel", end)
		grab = null
		if (!dragging.value) return
		dragging.value = false
		swallow = true
		store()
		onMoved()
	}

	// Resize at an edge or corner: the opposite side stays where it is; not past the map's edges.
	let stretch = null
	function startResize(event, edge) {
		const room = roomOf()
		if (event.button !== 0 || !room) return
		const card = box.value.getBoundingClientRect()
		const from = { left: card.left - room.left, top: card.top - room.top, width: card.width, height: card.height }
		stretch = { x: event.clientX, y: event.clientY, edge, from }
		window.addEventListener("pointermove", onResize)
		window.addEventListener("pointerup", endResize)
		window.addEventListener("pointercancel", endResize)
	}
	function onResize(event) {
		const room = roomOf()
		if (!room) return
		const { x, y, edge, from } = stretch
		const within = (by, start, length, all, atStart) =>
			atStart ? Math.max(PLACE_MARGIN - start, by) : Math.min(all - PLACE_MARGIN - start - length, by)
		const dx = within(event.clientX - x, from.left, from.width, room.width, edge.includes("w"))
		const dy = within(event.clientY - y, from.top, from.height, room.height, edge.includes("n"))
		const next = resizedBox(from, edge, dx, dy, resizable.min)
		chosen.value = { width: Math.round(next.width), height: Math.round(next.height) }
		place.value = placeOf(next, { width: room.width, height: room.height })
		// what holds it inside the map must know the new size at once, not one frame later
		Object.assign(size, chosen.value)
	}
	function endResize() {
		window.removeEventListener("pointermove", onResize)
		window.removeEventListener("pointerup", endResize)
		window.removeEventListener("pointercancel", endResize)
		stretch = null
		store()
		onMoved()
	}

	function roomOf() {
		if (fixed) return { left: 0, top: 0, width: window.innerWidth, height: window.innerHeight }
		return box.value?.offsetParent?.getBoundingClientRect() || null
	}

	function reset() {
		if (!place.value) return
		place.value = null
		if (resizable) chosen.value = { width: resizable.width, height: resizable.height }
		store()
		onMoved()
	}

	/** Whether a click on the handle really is one. */
	function isClick() {
		const real = !swallow
		swallow = false
		return real
	}

	onMounted(() => {
		if (typeof ResizeObserver === "undefined" || !box.value) return
		observer = new ResizeObserver(() => {
			size.width = box.value?.offsetWidth || size.width
			size.height = box.value?.offsetHeight || size.height
		})
		observer.observe(box.value)
	})
	onBeforeUnmount(() => {
		observer?.disconnect()
		if (stretch) endResize()
		window.removeEventListener("pointermove", move)
		window.removeEventListener("pointerup", end)
		window.removeEventListener("pointercancel", end)
	})

	return { place, style, dragging, start, startResize, reset, isClick }
}
