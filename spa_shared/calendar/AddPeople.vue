<template>
	<!-- "Add people" (#2481): type a name, Enter or a click adds that calendar. The list stays open
	     while adding, so several people take one search each and no other click. Teams and departments
	     are in it too (#2482); the server puts my own first. -->
	<div ref="root" class="relative w-56" @focusout="onFocusOut">
		<TextInput
			ref="field"
			v-model="query"
			type="search"
			autocomplete="off"
			role="combobox"
			aria-autocomplete="list"
			:aria-expanded="open"
			:aria-controls="listId"
			:aria-activedescendant="open && found.length ? `${listId}-${active}` : undefined"
			:aria-label="__('Add people')"
			:placeholder="full ? __('{0} people at most', [max]) : __('Add people')"
			:title="__('Add people (P)')"
			:disabled="full"
			@focus="show"
			@click="show"
			@keydown="onKeydown"
		>
			<template #prefix><FeatherIcon name="user-plus" class="h-4 w-4 text-ink-gray-5" /></template>
		</TextInput>
		<ul
			v-if="open"
			:id="listId"
			role="listbox"
			:aria-label="__('Colleagues')"
			class="absolute right-0 top-full z-30 mt-1 max-h-72 w-64 overflow-y-auto rounded-lg border border-outline-gray-2 bg-surface-white p-1 shadow-xl"
		>
			<!-- mousedown keeps the cursor in the field -->
			<li
				v-for="(person, index) in found"
				:id="`${listId}-${index}`"
				:key="person.calendar"
				role="option"
				:aria-selected="index === active"
				class="flex cursor-pointer items-center gap-2 rounded px-2 py-1 text-sm text-ink-gray-9"
				:class="index === active ? 'bg-surface-gray-3' : ''"
				@mousemove="active = index"
				@mousedown.prevent="add(person)"
			>
				<UserAvatar :name="person.calendar" :label="person.full_name" :image="person.image" size="xs" />
				<span class="min-w-0 flex-1">
					<span class="block truncate" :title="person.calendar">{{ person.full_name }}</span>
					<span v-if="person.kind || !person.connected" class="block text-xs text-ink-gray-6">
						{{ [person.kind && __(person.kind), !person.connected && __("Calendar not connected")].filter(Boolean).join(" · ") }}
					</span>
				</span>
			</li>
			<li v-if="!found.length" class="px-2 py-1 text-sm text-ink-gray-6" role="presentation">
				{{ colleagues ? __("Nobody found") : failed ? __("The list could not be loaded") : __("Loading…") }}
			</li>
		</ul>
	</div>
</template>

<script setup>
import { computed, nextTick, ref, watch } from "vue"
import { FeatherIcon, TextInput } from "frappe-ui"
import UserAvatar from "@spa/components/UserAvatar.vue"
import { __ } from "@spa/utils/i18n.js"
import { MAX_PEOPLE } from "./people.js"
import { matches } from "./sharing.js"

const props = defineProps({
	/** mailboxes shown already */
	chosen: { type: Array, required: true },
	/** () => Promise of [{ calendar, full_name, image, connected, kind }]; kind "" is a person */
	fetch: { type: Function, required: true },
	max: { type: Number, default: MAX_PEOPLE },
})
const emit = defineEmits(["add"])

const listId = "calendar-add-people"
const root = ref(null)
const field = ref(null)
const query = ref("")
const open = ref(false)
const active = ref(0)
const colleagues = ref(null)
const failed = ref(false)
let entered = false // Enter came before the list

const full = computed(() => props.chosen.length >= props.max)
const found = computed(() =>
	(colleagues.value || []).filter((person) => !props.chosen.includes(person.calendar) && matches(person, query.value))
)
watch(query, () => {
	entered = false
	active.value = 0
	open.value = true
})

async function show() {
	open.value = true
	if (colleagues.value) return
	failed.value = false
	try {
		colleagues.value = await props.fetch()
		if (entered && found.value.length) add(found.value[0])
	} catch {
		failed.value = true
	}
}

function add(person) {
	query.value = ""
	emit("add", person.calendar)
	nextTick(() => {
		active.value = Math.min(active.value, Math.max(0, found.value.length - 1))
		if (full.value) open.value = false
	})
}

function onKeydown(event) {
	const step = { ArrowDown: 1, ArrowUp: -1 }[event.key]
	if (step) {
		event.preventDefault()
		if (!open.value) show()
		else active.value = Math.min(found.value.length - 1, Math.max(0, active.value + step))
		nextTick(() => root.value?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" }))
	} else if (event.key === "Enter" && open.value) {
		event.preventDefault()
		if (found.value[active.value]) add(found.value[active.value])
		else entered = Boolean(query.value) && !colleagues.value
	} else if (event.key === "Escape") {
		event.preventDefault()
		event.stopPropagation()
		query.value = ""
		nextTick(() => (open.value = false))
		event.target.blur()
	}
}

function onFocusOut(event) {
	if (!root.value?.contains(event.relatedTarget)) open.value = false
}

defineExpose({ focus: () => root.value?.querySelector("input")?.focus() })
</script>
