// Fog of war (#2090) for a map page: the ground I have cleared, cleared further as my chip walks.
// The fog is only for looks; the server keeps what I cleared, in coarse blocks without times.
import { computed, onScopeDispose, ref, shallowRef, watch } from "vue"
import { blockAt, circleBlocks, decode, insideBlocks, landBlocks, landShows } from "../utils/fog.js"
import { contains } from "../utils/ophiceShapes.js"

const SEND_AFTER_MS = 2000

/**
 * @param {object} options
 * @param {() => {x:number, y:number, user?:string}|null} options.me  my chip
 * @param {() => object[]} [options.home]  places ({x, y, width, height}) that are always clear
 * @param {() => object[]} [options.spaces]  the map's spaces
 * @param {() => object[]} [options.areas]  the map's areas
 * @param {() => boolean} [options.airborne]  flying: only the landing place clears
 * @param {(blocks:number[]) => Promise|null} [options.send]  keeps cleared blocks
 */
export function useFog({ me, home = () => [], spaces = () => [], areas = () => [], airborne = () => false, send = null }) {
	const on = ref(false)
	const lifted = ref(false)
	const radius = ref(5)
	const cleared = shallowRef(decode(""))
	/** The people I have met and my team (user ids): I see them wherever they are (#2485). */
	const met = shallowRef(new Set())
	/** There is fog on my map right now. */
	const active = computed(() => on.value && !lifted.value)

	// Cleared here and not yet kept by the server.
	const unsent = new Set()
	let sendTimer = null

	/** The page's data came: {cleared, met, lifted, radius}, or null while the fog is off. Starts over. */
	function start(data) {
		clearTimeout(sendTimer)
		sendTimer = null
		unsent.clear()
		on.value = Boolean(data)
		if (!data) return
		radius.value = data.radius || radius.value
		lifted.value = Boolean(data.lifted)
		cleared.value = decode(data.cleared)
		met.value = new Set(data.met || [])
		look()
	}

	function clear(blocks) {
		const fresh = blocks.filter((block) => !cleared.value[block])
		if (!fresh.length) return
		// A new array: the map draws again only when something changed.
		const next = cleared.value.slice()
		for (const block of fresh) {
			next[block] = 1
			unsent.add(block)
		}
		cleared.value = next
		if (send && !sendTimer) sendTimer = setTimeout(flush, SEND_AFTER_MS)
	}

	/** A space turned up or moved (#2487; {x, y, width, height, clear, home}): its ground is in fog again,
	 *  or clear when I knew it in its old spot or it is my team's (home: up to its edges). The server has it already. Standing in it clears it. */
	function onSpace(message) {
		if (!on.value || !message) return
		const next = cleared.value.slice()
		for (const block of message.home ? landBlocks(message) : insideBlocks(message)) {
			next[block] = message.clear ? 1 : 0
			unsent.delete(block)
		}
		cleared.value = next
		look()
	}

	async function flush() {
		clearTimeout(sendTimer)
		sendTimer = null
		if (!send || !unsent.size) return
		const blocks = [...unsent]
		unsent.clear()
		try {
			await send(blocks)
		} catch {
			// The next step sends them again.
			blocks.forEach((block) => unsent.add(block))
		}
	}

	/**
	 * What I clear from here: the circle around me, all of the area and the space I stand in, and
	 * what is my home wherever it is. Not all of the Office: it is the whole old map.
	 */
	function look() {
		const chip = me()
		if (!active.value || !chip) return
		const blocks = home().flatMap(landBlocks)
		if (!airborne()) {
			const [cx, cy] = [chip.x + 0.5, chip.y + 0.5]
			blocks.push(...circleBlocks(chip.x, chip.y, radius.value))
			for (const s of spaces()) {
				if (s.space_type !== "Office" && cx >= s.x && cx < s.x + s.width && cy >= s.y && cy < s.y + s.height) blocks.push(...landBlocks(s))
			}
			for (const area of areas()) if (!area.closed && contains(area, cx, cy)) blocks.push(...landBlocks(area))
		}
		clear(blocks)
	}

	// Half a tile at a time: walking redraws the chip 60 times a second, the fog needs less.
	const spot = computed(() => {
		const chip = me()
		return chip ? `${Math.round(chip.x * 2)}:${Math.round(chip.y * 2)}` : ""
	})
	watch([spot, () => airborne(), home, spaces, areas, active], look)
	onScopeDispose(() => clearTimeout(sendTimer))

	/** All of a place's ground is clear. */
	const isAllClear = (rect) => !active.value || landBlocks(rect).every((block) => cleared.value[block])
	/** A place ({x, y, width, height}) of which I have seen at least a bit, or no fog at all. */
	const shows = (rect) => !active.value || landShows(cleared.value, rect)
	/** The ground under a point (tiles) is clear. */
	const isClear = (px, py) => !active.value || Boolean(cleared.value[blockAt(px, py)])

	/** We have met: the chat between us opened (the server keeps it, except for guests). */
	function meet(user) {
		if (active.value && user && !met.value.has(user)) met.value = new Set([...met.value, user])
	}
	const knows = (user) => !active.value || met.value.has(user)
	/** I see this chip: I know them, or they are inside my circle. */
	function sees(chip) {
		if (knows(chip.user)) return true
		const mine = me()
		return Boolean(mine) && Math.hypot(chip.x - mine.x, chip.y - mine.y) <= radius.value
	}

	return { on, lifted, active, radius, cleared, met, start, clear, onSpace, flush, unsent, shows, isClear, isAllClear, meet, knows, sees }
}
