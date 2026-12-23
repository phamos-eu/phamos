<template>
	<!--
		Find a person (#2448). There is no people list: people online are their chips on the map,
		anyone else is found here by name, online or not. A small card at the top left;
		Cmd/Ctrl+F puts the cursor in it. The server answers only typed queries, so no list of
		everyone is sent up front. Arrow keys pick a row, Enter opens it (not while the answer to
		the latest typing is still out: the rows are older), Esc clears and leaves.
	-->
	<div
		ref="root"
		class="ophice-card ophice-z-cards absolute left-3 top-3 w-64"
		data-no-pan
		data-testid="person-search"
		@focusout="onFocusOut"
	>
		<div class="relative">
			<FeatherIcon name="search" class="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-gray-5" />
			<input
				ref="field"
				v-model="query"
				type="search"
				class="h-9 w-full rounded-xl border-0 bg-transparent pl-8 pr-12 text-sm text-ink-gray-9 placeholder-ink-gray-5 focus:ring-0"
				:placeholder="__('Find a person')"
				:aria-label="__('Find a person')"
				role="combobox"
				:aria-expanded="open"
				aria-controls="ophice-person-results"
				:aria-activedescendant="active >= 0 ? `ophice-person-${active}` : undefined"
				autocomplete="off"
				data-testid="person-search-field"
				@focus="focused = true"
				@keydown.down.prevent="active = moveActive(active, 1, results.length)"
				@keydown.up.prevent="active = moveActive(active, -1, results.length)"
				@keydown.enter.prevent="!searching && pick(results[active] || results[0])"
				@keydown.esc.stop.prevent="clear"
			/>
			<kbd
				v-if="!query"
				class="person-search__keys pointer-events-none absolute right-2 top-1/2 -translate-y-1/2"
				data-testid="person-search-keys"
			>{{ SHORTCUT }}</kbd>
		</div>
		<ul
			v-if="open"
			id="ophice-person-results"
			role="listbox"
			class="max-h-80 overflow-y-auto border-t border-outline-gray-2 p-1"
			data-testid="person-search-results"
		>
			<li v-if="!results.length" class="px-2 py-1.5 text-xs text-ink-gray-5" data-testid="person-search-empty">
				{{ searching ? __("Loading…") : __("No one found") }}
			</li>
			<li v-for="(person, index) in results" :id="`ophice-person-${index}`" :key="person.user" role="option" :aria-selected="index === active">
				<button
					type="button"
					class="flex w-full items-center gap-2.5 rounded-lg px-1.5 py-1.5 text-left"
					:class="index === active ? 'bg-surface-gray-3' : 'hover:bg-surface-gray-2'"
					data-testid="person-search-result"
					:data-presence="person.presence"
					@mousedown.prevent
					@mouseenter="active = index"
					@click="pick(person)"
				>
					<span class="relative flex-shrink-0" :class="{ 'opacity-60': person.presence !== 'online' }">
						<UserAvatar :name="person.user" :label="person.full_name" :image="person.user_image" size="sm" />
						<span
							class="absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full border-2 border-surface-white"
							:class="dotClass(person)"
						/>
					</span>
					<span class="min-w-0 flex-1">
						<span class="block truncate text-sm">{{ person.full_name }}</span>
						<span class="flex items-center gap-1 truncate text-xs text-ink-gray-5">
							<FeatherIcon v-if="lineOf(person).icon" :name="lineOf(person).icon" class="h-3 w-3 flex-shrink-0" />
							<span class="truncate">{{ lineOf(person).text }}</span>
						</span>
					</span>
				</button>
			</li>
		</ul>
	</div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue"
import { call, FeatherIcon } from "frappe-ui"
import UserAvatar from "@spa/components/UserAvatar.vue"
import { __ } from "@spa/utils/i18n.js"
import { createSearch, moveActive, resultLine, resultPlace, SEARCH_MIN_CHARS, searchShortcut } from "../utils/personSearch.js"

const emit = defineEmits(["pick"])

const SHORTCUT = searchShortcut()
const root = ref(null)
const field = ref(null)
const query = ref("")
const results = ref([])
const active = ref(-1)
const focused = ref(false)
// A query sent and not answered yet: "Loading…" instead of "No one found".
const searching = ref(false)

const search = createSearch(
	(q) => call("phamos.api.ophice.search_people", { query: q }),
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

const open = computed(() => focused.value && query.value.trim().length >= SEARCH_MIN_CHARS)

function dotClass(person) {
	if (person.presence !== "online") return "bg-surface-gray-4"
	if (person.status?.kind === "away") return "bg-surface-gray-5"
	if (person.status?.kind === "brb") return "bg-amber-500"
	return "bg-green-500"
}
function lineOf(person) {
	const line = resultLine(person)
	// Where they stand (#2432): "Online · in Kitchen".
	const place = resultPlace(person)
	return { icon: line.icon, text: [__(line.label), line.note, place && __("in {0}", [place])].filter(Boolean).join(" · ") }
}

/** Open a result: the parent centres the map on them (online) and opens their actions beside this card. */
function pick(person) {
	if (!person) return
	const box = root.value?.getBoundingClientRect()
	emit("pick", person, { clientX: (box?.right ?? 270) + 4, clientY: (box?.top ?? 12) - 8 })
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

defineExpose({ focus, clear })
</script>

<style scoped>
/* The shortcut, as under the Phriend ball: small and muted. */
.person-search__keys {
	padding: 0 5px;
	border: 1px solid var(--outline-gray-2);
	border-radius: 5px;
	font-family: inherit;
	font-size: 10px;
	line-height: 16px;
	color: var(--ink-gray-5);
}
</style>
