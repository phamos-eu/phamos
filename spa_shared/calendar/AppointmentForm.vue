<template>
	<!--
		A new appointment, or one of my own (#2483), beside the week. Everything is on screen, nothing
		folded away. Enter saves, Esc closes; "Private" and "All day" of an existing appointment take
		effect with the click. Going elsewhere saves what was typed, Esc doesn't.
	-->
	<aside
		class="overflow-y-auto border-outline-gray-2 bg-surface-white px-4 py-3"
		:aria-label="draft ? __('New appointment') : __('Edit appointment')"
		@keydown.esc.stop.prevent="close"
	>
		<form :class="stacked ? 'grid grid-cols-2 gap-x-6' : ''" @submit.prevent="save(true)" @keydown="onKeydown">
			<div class="space-y-2.5" :inert="asking">
				<div class="flex items-center gap-1">
					<TextInput
						ref="title"
						v-model="form.title"
						class="min-w-0 flex-1"
						:placeholder="__('Title')"
						:aria-label="__('Title')"
						autocomplete="off"
					/>
					<Button type="button" v-if="!stacked" variant="ghost" icon="x" :label="__('Close (Esc)')" :title="__('Close (Esc)')" @click="close" />
				</div>

				<div class="flex gap-1.5">
					<Button type="button" :variant="form.allDay ? 'solid' : 'subtle'" :aria-pressed="form.allDay" @click="toggle('allDay')">{{ __("All day") }}</Button>
					<Button type="button"
						:variant="form.private ? 'solid' : 'subtle'"
						:aria-pressed="form.private"
						:title="__('Colleagues only see “Busy”')"
						@click="toggle('private')"
					>
						<template #prefix><FeatherIcon name="lock" class="h-3.5 w-3.5" /></template>
						{{ __("Private") }}
					</Button>
					<Button
						v-if="!draft && !asking"
						type="button"
						class="ml-auto"
						variant="ghost"
						icon="trash-2"
						:label="__('Delete (Del)')"
						:title="__('Delete (Del)')"
						:disabled="row?.status === 'sending'"
						@click="editing.remove(item.entry)"
					/>
				</div>

				<div class="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-2 gap-y-1.5">
					<template v-for="edge in EDGES" :key="edge.name">
						<span class="text-xs text-ink-gray-6">{{ __(edge.label) }}</span>
						<TextInput v-model="form[edge.day]" type="date" :class="form.allDay ? 'col-span-2' : ''" :aria-label="__(edge.dayLabel)" />
						<TextInput v-if="!form.allDay" v-model="form[edge.time]" type="time" :aria-label="__(edge.timeLabel)" />
					</template>
				</div>

				<TextInput v-model="form.location" :maxlength="MAX_PLACE" :placeholder="__('Place')" :aria-label="__('Place')" autocomplete="off" />
			</div>

			<div class="space-y-2.5" :class="stacked ? '' : 'mt-2.5'">
				<div class="flex items-start gap-1">
					<Textarea :inert="asking" v-model="form.description" class="min-w-0 flex-1" :rows="stacked ? 3 : 5" :placeholder="__('Details')" :aria-label="__('Details')" />
					<Button type="button" v-if="stacked" variant="ghost" icon="x" :label="__('Close (Esc)')" :title="__('Close (Esc)')" @click="close" />
				</div>
				<p v-for="href in links" :key="href" class="truncate text-sm"><LinkedText :text="href" /></p>

				<div v-if="people.length">
					<h3 class="text-xs text-ink-gray-6">{{ __("Attendees") }}</h3>
					<ul class="mt-1 flex max-h-24 flex-wrap gap-1 overflow-y-auto">
						<li
							v-for="person in people"
							:key="person.id"
							class="inline-flex max-w-full items-center gap-1 rounded-full bg-surface-gray-2 px-2 py-0.5 text-xs text-ink-gray-8"
							:title="person.id"
						>
							<span class="truncate">{{ person.label }}</span>
							<button
								v-if="draft"
								type="button"
								class="-mr-1 flex-none rounded-full p-0.5 text-ink-gray-6 hover:bg-surface-gray-4 focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
								:aria-label="__('Remove {0}', [person.label])"
								@click="editing.uninvite(person.id)"
							>
								<FeatherIcon name="x" class="h-3 w-3" />
							</button>
						</li>
					</ul>
				</div>

				<!-- one thing at a time: the question, what went wrong, or the buttons -->
				<div v-if="asking" ref="question" class="rounded bg-surface-amber-1 px-3 py-2" role="alert">
					<p class="text-sm font-medium">{{ questionText(row.kind, row.people) }}</p>
					<div class="mt-2 flex flex-wrap gap-1.5">
						<Button type="button" variant="solid" :theme="row.kind === 'delete' ? 'red' : 'gray'" data-agree @click="editing.agree(item.entry)">
							{{ row.kind === "delete" ? __("Delete") : __("Send") }}
						</Button>
						<Button type="button" @click="editing.discard(item.entry)">{{ { create: __("Back"), change: __("Discard change") }[row.kind] || __("Keep") }}</Button>
					</div>
				</div>
				<div v-else-if="problem" class="rounded bg-surface-red-1 px-3 py-2" role="alert">
					<p class="text-sm font-medium text-ink-red-4">{{ row ? __("Not saved") : __("The last change did not reach Mailcow") }}</p>
					<p class="break-words text-sm text-ink-gray-8">{{ problem }}</p>
					<div class="mt-2 flex flex-wrap gap-1.5">
						<Button type="button" variant="solid" @click="editing.retry(item.entry)">{{ __("Try again") }}</Button>
						<Button v-if="row" type="button" @click="editing.discard(item.entry)">{{ __("Discard change") }}</Button>
					</div>
				</div>

				<p v-if="complaint" class="text-sm text-ink-red-4" role="alert">{{ complaint }}</p>
				<div v-if="!asking" class="flex flex-wrap items-center gap-1.5">
					<Button v-if="draft || dirty" type="submit" variant="solid" :title="__('Save (Enter)')">{{ __("Save") }}</Button>
					<span v-if="row?.status === 'sending'" class="text-sm text-ink-gray-6" role="status">{{ __("Sending…") }}</span>
					<template v-if="!draft">
						<Button type="button" v-if="item.entry.in_mailcow && sogoUrl" variant="ghost" :link="sogoDayUrl(sogoUrl, item.start)">{{ __("Open in SOGo") }}</Button>
						<Button type="button"
							v-if="item.entry.record"
							variant="ghost"
							:link="deskRecordUrl(item.entry.record.doctype, item.entry.record.name)"
						>
							{{ __("Open {0}", [__(item.entry.record.doctype)]) }}
						</Button>
					</template>
				</div>
			</div>
		</form>
	</aside>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue"
import { Button, FeatherIcon, Textarea, TextInput } from "frappe-ui"
import { deskRecordUrl } from "@spa/utils/deskUrl.js"
import { __ } from "@spa/utils/i18n.js"
import LinkedText from "./LinkedText.vue"
import { changesBetween, DRAFT_ID, problemOf, questionText, valuesOf } from "./edit.js"
import { fieldsOf, movedEnd, valuesFrom } from "./formFields.js"
import { sogoDayUrl, splitLinks } from "./text.js"

const props = defineProps({
	/** the appointment, as in the grid; for a new one its times follow clicks in the grid */
	item: { type: Object, required: true },
	/** from useEditing.js */
	editing: { type: Object, required: true },
	sogoUrl: { type: String, default: "" },
	/** below the week, in its full width */
	stacked: { type: Boolean, default: false },
})

const draft = computed(() => props.item.entry.id === DRAFT_ID)
/** what is on its way for this appointment, see createEditor in edit.js */
const row = computed(() => (draft.value ? null : props.editing.rowOf(props.item.entry)))
const asking = computed(() => row.value?.status === "asking")

const MAX_PLACE = 140 // as the Event's field
const EDGES = [
	{ name: "start", label: "Start", day: "startDay", time: "startTime", dayLabel: "First day", timeLabel: "Start time" },
	{ name: "end", label: "End", day: "endDay", time: "endTime", dayLabel: "Last day", timeLabel: "End time" },
]

let before = valuesOf(props.item)
const base = ref(before)
const form = reactive(fieldsOf(before))
const values = computed(() => valuesFrom(form))
const valid = computed(() => !problemOf({ ...values.value, title: "x" }, base.value))
const dirty = computed(() => !draft.value && (!valid.value || Object.keys(changesBetween(base.value, values.value)).length > 0))
const complaint = ref("")
const problem = computed(() => (draft.value ? "" : row.value ? row.value.error : props.item.entry.sync_error) || "")
const links = computed(() => {
	const found = splitLinks(`${form.location} ${form.description}`).flatMap((part) => part.href || [])
	return [...new Set(found)].slice(0, 3)
})
const people = computed(() =>
	draft.value
		? props.item.entry.attendees
		: (props.item.entry.attendees || []).map(({ email, name }) => ({ id: email, label: name || email }))
)

// A newer version, or a click elsewhere in the grid: take what is new, keep what was typed.
const TIMES = ["allDay", "startDay", "startTime", "endDay", "endTime"]
let taking = false
watch(
	() => props.item,
	(item) => {
		const old = fieldsOf(before)
		before = valuesOf(item)
		base.value = before
		const now = fieldsOf(before)
		const names = Object.keys(now).filter((name) => form[name] === old[name] || (draft.value && TIMES.includes(name)))
		const pointed = names.some((name) => TIMES.includes(name) && form[name] !== now[name])
		taking = true
		for (const name of names) form[name] = now[name]
		taking = false
		if (draft.value && pointed) focusTitle()
	}
)

// The end goes along with the start, so the length stays; half-typed starts don't count.
let start = { day: form.startDay, time: form.startTime }
watch(
	() => [form.startDay, form.startTime, form.allDay],
	([day, time]) => {
		if (Number.isNaN(values.value.start.getTime())) return
		if (!taking) Object.assign(form, movedEnd(form, start.day, start.time))
		start = { day, time }
	},
	{ flush: "sync" }
)
watch(values, (now) => {
	complaint.value = ""
	if (draft.value && valid.value) props.editing.type(now)
})

/** `done`: with Enter or the button, then the panel closes as well. */
function save(done = false) {
	complaint.value = problemOf(values.value, base.value)
	if (complaint.value) return
	if (draft.value) return props.editing.create(values.value)
	const changes = changesBetween(base.value, values.value)
	before = base.value = values.value // saved once, also when the panel closes with it
	props.editing.change(props.item.entry, changes, done)
}

function toggle(name) {
	form[name] = !form[name]
	if (!draft.value) save()
}

let givenUp = false
function close() {
	givenUp = !asking.value
	props.editing.close(props.item.entry)
}

function onKeydown(event) {
	// Enter adds a line in the details; with Ctrl or Cmd it saves from there too
	if (event.key !== "Enter" || event.isComposing) return
	if (event.ctrlKey || event.metaKey || event.target.tagName === "INPUT") {
		event.preventDefault()
		save(true)
	}
}

const title = ref(null)
const question = ref(null)
const focusTitle = () => title.value?.el?.focus({ preventScroll: true })
onMounted(() => {
	if (draft.value) focusTitle()
})
// "Back" from the question
watch(draft, (isDraft) => isDraft && focusTitle(), { flush: "post" })
watch(
	asking,
	async (isAsking) => {
		if (!isAsking) return
		await nextTick()
		question.value?.querySelector("[data-agree]")?.focus()
	},
	{ immediate: true }
)
onBeforeUnmount(() => {
	if (!draft.value && !givenUp && dirty.value && !problemOf(values.value, base.value)) save()
})
</script>
