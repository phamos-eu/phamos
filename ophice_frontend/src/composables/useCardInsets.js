// The cards over the map report what they cover (#2449). A card registers with `track(key, side)`
// as its ref; a ResizeObserver keeps `insets` current (a card opens, closes or changes size), and
// `measure()` reads the cards afresh before an explicit centring (a card may have been dragged).
// Opening or closing a card never moves the map: only the next centring uses the new insets.
import { onBeforeUnmount, reactive, shallowRef, watch } from "vue"
import { edgeCards, insetsFrom } from "../utils/cardInsets.js"

/**
 * @param {() => {width:number, height:number}} viewSize  the map's view; it starts at the window's top left
 */
export function useCardInsets(viewSize) {
	const cards = new Map()
	// One callback per card: a new function on every render would make Vue call it again each time.
	const callbacks = new Map()
	const insets = reactive({ left: 0, right: 0, top: 0, bottom: 0 })
	/** What each card on the right covers, by key: px from the map's right edge. */
	const coveredRight = reactive({})
	/** What the cards mean for the markers at the edge: `edgeCards`. */
	const edge = shallowRef(edgeCards([], viewSize()))
	const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => measure())

	function measure() {
		const list = []
		for (const [key, { el, side }] of cards) {
			if (!el?.isConnected) continue
			const rect = el.getBoundingClientRect()
			// Hidden (the menus in a meeting): it covers nothing. Its rect is all zeros, which would
			// read as a card from the left edge on.
			if (rect.right <= rect.left || rect.bottom <= rect.top) {
				delete coveredRight[key]
				continue
			}
			list.push({ side, rect })
			if (side === "right") coveredRight[key] = Math.max(0, viewSize().width - rect.left)
			else delete coveredRight[key]
		}
		Object.assign(insets, insetsFrom(list, viewSize()))
		edge.value = edgeCards(list, viewSize())
		return { ...insets }
	}

	/** A ref callback for a card (an element or a component) on that side of the map. */
	function track(key, side) {
		const id = `${key}:${side}`
		if (!callbacks.has(id)) callbacks.set(id, attach(key, side))
		return callbacks.get(id)
	}

	function attach(key, side) {
		return (target) => {
			const el = elementOf(target)
			const old = cards.get(key)
			if (old?.el === el && old?.side === side) return
			if (old?.el) observer?.unobserve(old.el)
			if (el) {
				cards.set(key, { el, side })
				observer?.observe(el)
			} else {
				cards.delete(key)
				delete coveredRight[key]
			}
			measure()
		}
	}

	/**
	 * The card's element. A component whose template starts with a comment has a fragment root when
	 * comments are kept (development builds): its `$el` is then that comment, the card comes after it.
	 */
	function elementOf(target) {
		let node = target?.$el ?? target ?? null
		while (node && !(node instanceof Element)) node = node.nextSibling ?? null
		return node
	}

	// A new window size moves the cards at the right and the bottom without changing their size.
	watch(() => [viewSize().width, viewSize().height], measure, { flush: "post" })

	onBeforeUnmount(() => observer?.disconnect())
	return { insets, edge, coveredRight, track, measure }
}
