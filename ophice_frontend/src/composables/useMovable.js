// Drag a card over the map by its handle and keep it there (PM, 2026-12-23): the menus and the
// dialog of several people. Remembered in this browser; a double click on the handle puts it back.
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue"
import { DRAG_FROM_PX, parsePlace, placeOf, placeStyle } from "../utils/windowPlace.js"

/**
 * @param {string} key  localStorage key
 * @param {import("vue").Ref<HTMLElement>} box  the card; it sits absolute in the map when moved
 * @param {{onMoved?: () => void, fixed?: boolean}} options  onMoved: after a drag or a reset;
 *   fixed: the card is placed in the window, not in the map (it can lie over a cockpit)
 */
export function useMovable(key, box, { onMoved = () => {}, fixed = false } = {}) {
	const place = ref(read())
	const dragging = ref(false)
	const size = reactive({ width: 0, height: 0 })
	let grab = null
	let observer = null
	// A drag that started on a button ends with a click on it: that one is not a click.
	let swallow = false

	function read() {
		try {
			return parsePlace(localStorage.getItem(key))
		} catch {
			return null
		}
	}
	function store() {
		try {
			if (place.value) localStorage.setItem(key, JSON.stringify(place.value))
			else localStorage.removeItem(key)
		} catch {
			// private window: back in its place after a reload
		}
	}

	/** The CSS of a moved card; null while it sits in its own place. */
	const style = computed(() => (place.value ? { position: fixed ? "fixed" : "absolute", ...placeStyle(place.value, size) } : null))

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
	function roomOf() {
		if (fixed) return { left: 0, top: 0, width: window.innerWidth, height: window.innerHeight }
		return box.value?.offsetParent?.getBoundingClientRect() || null
	}

	function reset() {
		if (!place.value) return
		place.value = null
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
		window.removeEventListener("pointermove", move)
		window.removeEventListener("pointerup", end)
		window.removeEventListener("pointercancel", end)
	})

	return { place, style, dragging, start, reset, isClick }
}
