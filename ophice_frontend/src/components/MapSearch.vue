<template>
	<!--
		Search: finds everything on the map by name, also in parts this page has not loaded: people
		(online or not, #2448: there is no people list) and guests, spaces, meeting areas, flags and
		my meeting points. A small card at the top left; Cmd/Ctrl+F puts the cursor in it. The
		server answers only typed queries, so no list of everyone is sent up front. Arrow keys pick
		a row, Enter opens it (not while the answer to the latest typing is still out: the rows are
		older), Esc clears and leaves.
		While the field is empty it can be dragged anywhere on the map (a double click puts it back).
		On purpose nothing says so (PM, 2026-12-23): people find out, or ask each other.
	-->
	<div
		ref="root"
		class="ophice-card ophice-z-cards absolute flex w-64"
		:class="[place ? '' : 'left-3 top-3', upwards ? 'flex-col-reverse' : 'flex-col', { 'map-search--dragging': dragging, 'map-search--behind': behind }]"
		:style="style"
		data-no-pan
		data-testid="map-search"
		@focusout="onFocusOut"
	>
		<div class="map-search__field relative flex-shrink-0" @pointerdown="onPress" @dblclick="query || reset()">
			<FeatherIcon name="search" class="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-gray-5" />
			<input
				ref="field"
				v-model="query"
				type="search"
				class="h-9 w-full rounded-xl border-0 bg-transparent pl-8 pr-12 text-sm text-ink-gray-9 placeholder-ink-gray-5 focus:ring-0"
				:placeholder="__('Search')"
				:aria-label="__('Search the map')"
				role="combobox"
				:aria-expanded="open"
				aria-controls="ophice-search-results"
				:aria-activedescendant="active >= 0 ? `ophice-search-${active}` : undefined"
				autocomplete="off"
				data-testid="map-search-field"
				@focus="focused = true"
				@keydown.down.prevent="active = moveActive(active, 1, results.length)"
				@keydown.up.prevent="active = moveActive(active, -1, results.length)"
				@keydown.enter.prevent="!searching && pick(results[active] || results[0])"
				@keydown.esc.stop.prevent="clear"
			/>
			<kbd
				v-if="!query"
				class="map-search__keys pointer-events-none absolute right-2 top-1/2 -translate-y-1/2"
				data-testid="map-search-keys"
			>{{ SHORTCUT }}</kbd>
		</div>
		<ul
			v-if="open"
			id="ophice-search-results"
			role="listbox"
			class="map-search__results overflow-y-auto border-outline-gray-2 p-1"
			:class="upwards ? 'border-b' : 'border-t'"
			data-testid="map-search-results"
		>
			<li v-if="!results.length" class="px-2 py-1.5 text-xs text-ink-gray-5" data-testid="map-search-empty">
				{{ searching ? __("Loading…") : __("Nothing found.") }}
			</li>
			<template v-for="(result, index) in results" :key="`${result.type}:${result.user || result.name}`">
				<li
					v-if="headingAt(results, index)"
					role="presentation"
					class="px-1.5 pb-0.5 pt-1.5 text-xs font-medium text-ink-gray-5"
					data-testid="map-search-heading"
				>
					{{ __(headingAt(results, index)) }}
				</li>
				<li :id="`ophice-search-${index}`" role="option" :aria-selected="index === active">
					<button
						:ref="(el) => (rows[index] = el)"
						type="button"
						class="flex w-full items-center gap-2.5 rounded-lg px-1.5 py-1.5 text-left"
						:class="index === active ? 'bg-surface-gray-3' : 'hover:bg-surface-gray-2'"
						data-testid="map-search-result"
						:data-type="result.type"
						:data-presence="result.presence"
						@mousedown.prevent
						@mouseenter="active = index"
						@click="pick(result)"
					>
						<span v-if="isPerson(result)" class="relative flex-shrink-0" :class="{ 'opacity-60': result.presence !== 'online' }">
							<UserAvatar :name="result.user" :label="result.full_name" :image="result.user_image" size="sm" />
							<span
								class="absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full border-2 border-surface-white"
								:class="dotClass(result)"
							/>
						</span>
						<span v-else-if="result.type === 'flag'" class="h-7 w-7 flex-shrink-0 p-0.5">
							<FlagIcon :color="result.color" :pattern="result.pattern" />
						</span>
						<!-- A meeting area in its colour on the map. -->
						<span
							v-else
							class="flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-md bg-surface-gray-3 text-ink-gray-7"
							:style="result.type === 'area' ? { background: `hsl(${result.color_hue ?? 265} 70% 42% / 0.32)` } : null"
						>
							<FeatherIcon :name="placeIcon(result)" class="h-3.5 w-3.5" />
						</span>
						<span class="min-w-0 flex-1">
							<span class="block truncate text-sm">{{ result.title }}</span>
							<span v-if="lineOf(result).text" class="flex items-center gap-1 truncate text-xs text-ink-gray-5">
								<FeatherIcon v-if="lineOf(result).icon" :name="lineOf(result).icon" class="h-3 w-3 flex-shrink-0" />
								<span class="truncate">{{ lineOf(result).text }}</span>
							</span>
						</span>
					</button>
				</li>
			</template>
		</ul>
	</div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue"
import { call, FeatherIcon } from "frappe-ui"
import UserAvatar from "@spa/components/UserAvatar.vue"
import { __ } from "@spa/utils/i18n.js"
import { useMovable } from "../composables/useMovable.js"
import { createSearch, headingAt, moveActive, placeIcon, resultLine, resultPlace, SEARCH_MIN_CHARS, searchShortcut } from "../utils/mapSearch.js"
import FlagIcon from "./FlagIcon.vue"

defineProps({
	/** A call with one person is open: its window goes in front, unless I am in the search. */
	behind: { type: Boolean, default: false },
})
/** `pick`: a result and where its menu may open. `moved`: the card was dragged or put back. */
const emit = defineEmits(["pick", "moved"])

const SHORTCUT = searchShortcut()
// A person's menu (ChatWithMenu) with the gap around it.
const MENU_WIDTH = 372
const root = ref(null)
const field = ref(null)
const query = ref("")
const results = ref([])
const active = ref(-1)
const rows = []
// The list scrolls: the row the arrow keys pick stays in sight.
watch(active, (index) => nextTick(() => rows[index]?.scrollIntoView({ block: "nearest" })))
const focused = ref(false)
// A query sent and not answered yet: "Loading…" instead of "Nothing found.".
const searching = ref(false)

const search = createSearch(
	(q) => call("phamos.api.ophice_search.search_map", { query: q }),
	(list, q) => {
		if (q !== query.value.trim()) return
		results.value = list
		active.value = list.length ? 0 : -1
		searching.value = false
	}
)
watch(query, (value) => {
	searching.value = value.trim().length >= SEARCH_MIN_CHARS
	search.run(value)
})
onBeforeUnmount(search.cancel)

const { place, style, dragging, start, reset } = useMovable("phamos_ophice_search", root, {
	onMoved: () => {
		// The press that began the drag also put the cursor in the field: the keys go back to the map.
		if (!wasFocused) field.value?.blur()
		emit("moved")
	},
})
const moved = computed(() => Boolean(place.value))
// In the lower half of the map the results open above the field, which stays where it is.
const upwards = computed(() => place.value?.y === "bottom")
let wasFocused = false
/** With text in the field the pointer selects it, as in any field. */
function onPress(event) {
	wasFocused = focused.value
	if (!query.value) start(event, { onButton: true })
}

const open = computed(() => focused.value && query.value.trim().length >= SEARCH_MIN_CHARS)

const isPerson = (result) => result.type === "person" || result.type === "guest"

function dotClass(person) {
	if (person.presence !== "online") return "bg-surface-gray-4"
	if (person.status?.kind === "away") return "bg-surface-gray-5"
	if (person.status?.kind === "brb") return "bg-amber-500"
	return "bg-green-500"
}
/** The line under a name: a person's status and place, what a space or area is, who set a point. */
function lineOf(result) {
	if (!isPerson(result)) return { icon: "", text: result.detail }
	if (result.type === "guest") return { icon: "", text: __("Guest") }
	const line = resultLine(result)
	// Where they stand (#2432): "Online · in Kitchen".
	const place = resultPlace(result)
	// Someone I have not met on the map (fog of war, #2485): found, but not where they are.
	const unmet = result.met === 0 && __("Not met yet")
	return { icon: line.icon, text: [__(line.label), line.note, unmet, place && __("in {0}", [place])].filter(Boolean).join(" · ") }
}

/** Open a result: the parent brings the map to it; a person's actions open beside this card. */
function pick(result) {
	if (!result) return
	const box = root.value?.getBoundingClientRect() || { left: 12, right: 268, top: 12 }
	// Beside this card: on its right, or on its left where the menu would not fit.
	const right = box.right + MENU_WIDTH <= window.innerWidth
	emit("pick", result, { clientX: right ? box.right + 4 : Math.max(0, box.left - MENU_WIDTH), clientY: box.top - 8 })
	clear()
}
/** Esc, or after a pick: empty the field and give the keys back to the map. */
function clear() {
	search.cancel()
	query.value = ""
	results.value = []
	active.value = -1
	field.value?.blur()
}
function onFocusOut(event) {
	if (!root.value?.contains(event.relatedTarget)) focused.value = false
}
/** Cmd/Ctrl+F (from the map's key handler). */
function focus() {
	field.value?.focus()
	field.value?.select()
}

defineExpose({ focus, clear, moved })
</script>

<style scoped>
/* A finger drags the card instead of scrolling the page. */
.map-search__field {
	touch-action: none;
}
.map-search--dragging {
	opacity: 0.9;
}
/* The call's window opens at the top: the name of who I talk to must not be under the search. */
.map-search--behind:not(:focus-within) {
	z-index: var(--ophice-z-map-overlay);
}
/* Always room for the list between the field and the far side of the map. */
.map-search__results {
	max-height: min(24rem, calc(50vh - 3.5rem));
}
/* The shortcut, as under the Phriend ball: small and muted. */
.map-search__keys {
	padding: 0 5px;
	border: 1px solid var(--outline-gray-2);
	border-radius: 5px;
	font-family: inherit;
	font-size: 10px;
	line-height: 16px;
	color: var(--ink-gray-5);
}
</style>
