<template>
	<!--
		What is about me, on my own chip: my timesheet timer first (#2101, the `top` slot), my status
		(#2053: available, be right back, or away until a time), my flag and the chat notifications
		(#2496, from the old sidebar) and a few settings (#2448).
	-->
	<div
		ref="card"
		class="fixed max-h-[calc(100vh-1rem)] w-80 space-y-3 overflow-y-auto rounded-xl border border-outline-gray-2 bg-surface-white p-3 text-sm text-ink-gray-9 shadow-xl"
		:class="{ 'pointer-events-none opacity-20': draggingFlag }"
		:style="place"
		role="dialog"
		:aria-label="__('My status')"
		data-testid="status-menu"
		@keydown.esc.stop.prevent="$emit('close')"
	>
		<template v-if="$slots.top">
			<slot name="top" />
			<div class="border-t border-outline-gray-1" />
		</template>
		<div ref="root" class="space-y-3">
			<div v-if="$slots.top" class="text-xs font-medium text-ink-gray-5">{{ __("Availability") }}</div>
			<div class="flex gap-1 rounded-lg bg-surface-gray-2 p-1">
				<button
					v-for="option in options"
					:key="option.kind"
					type="button"
					class="flex flex-1 items-center justify-center gap-1 rounded-md px-2 py-1 text-xs"
					:class="kind === option.kind ? 'bg-surface-white font-medium text-ink-gray-9 shadow-sm' : 'text-ink-gray-6 hover:text-ink-gray-8'"
					:data-testid="`status-${option.kind || 'available'}`"
					@click="kind = option.kind"
				>
					<FeatherIcon :name="option.icon" class="h-3.5 w-3.5" />
					{{ option.label }}
				</button>
			</div>
			<form v-if="kind" class="space-y-3" @submit.prevent="save">
				<FormControl
					v-model="note"
					:label="__('Note')"
					:placeholder="kind === 'away' ? __('Doctor\'s appointment') : __('Getting a coffee')"
					:maxlength="140"
					autofocus
				/>
				<div v-if="kind === 'away'" class="space-y-1.5">
					<label class="block text-xs text-ink-gray-6" for="ophice-back-at">{{ __("Back at") }}</label>
					<input
						id="ophice-back-at"
						v-model="backAt"
						type="datetime-local"
						:min="minInput"
						class="form-input w-full rounded border-outline-gray-2 bg-surface-gray-2 text-sm text-ink-gray-9"
						data-testid="status-back-at"
					/>
					<div class="flex flex-wrap gap-1">
						<button
							v-for="quick in quicks"
							:key="quick.label"
							type="button"
							class="rounded-full bg-surface-gray-2 px-2 py-0.5 text-xs text-ink-gray-7 hover:bg-surface-gray-3"
							@click="backAt = toLocalInput(quick.at())"
						>
							{{ quick.label }}
						</button>
					</div>
					<p class="text-xs text-ink-gray-5">
						{{ __("Your time zone: {0}. Everyone sees the time on their own clock.", [zone || "?"]) }}
					</p>
				</div>
				<p v-else class="text-xs text-ink-gray-5">{{ __("Shown above your chip until you move again.") }}</p>
				<button type="submit" class="hidden" />
			</form>
			<p v-if="error" class="text-xs text-ink-red-4">{{ error }}</p>
			<div class="flex justify-end gap-2">
				<Button variant="ghost" @click="$emit('close')">{{ __("Cancel") }}</Button>
				<Button variant="solid" :loading="busy" data-testid="status-save" @click="save">{{ __("Set status") }}</Button>
			</div>
		</div>
		<!-- My flag and the chat notifications (#2496): they take effect at once. -->
		<div class="-mx-1.5 border-t border-outline-gray-1 pt-2 text-xs text-ink-gray-8" data-testid="status-mine">
			<!-- My flag (#2130): click it then click the map, or drag it there. -->
			<button
				v-if="!flag"
				type="button"
				class="flex w-full cursor-grab items-center gap-2 rounded-md px-1.5 py-1 text-left hover:bg-surface-gray-2"
				draggable="true"
				:title="__('Plant your flag: click it, then click on the map, or drag it onto the map')"
				data-testid="flag-button"
				@click="$emit('flag-place')"
				@dragstart="onFlagDragStart"
				@dragend="onFlagDragEnd"
			>
				<span class="h-5 w-5 flex-shrink-0"><FlagIcon :color="flagLook.color" :pattern="flagLook.pattern" /></span>
				<span class="truncate">{{ __("Plant your flag") }}</span>
			</button>
			<div
				v-else
				class="flex items-center gap-2 px-1.5 py-1"
				:title="__('Your flag is planted. Drag it on the map to move it; click it for colour, pattern or to take it down.')"
				data-testid="flag-planted"
			>
				<span class="h-5 w-5 flex-shrink-0"><FlagIcon :color="flag.color" :pattern="flag.pattern" /></span>
				<span class="truncate">{{ __("Your flag is planted") }}</span>
			</div>
			<!-- Encounter alert (#2135): asks for browser notifications, mutes chime and notification. -->
			<button
				type="button"
				class="flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left hover:bg-surface-gray-2"
				:title="bellTitle"
				:aria-pressed="bell === 'on' || bell === 'blocked'"
				data-testid="encounter-bell"
				@click="$emit('bell')"
			>
				<span class="flex h-5 w-5 flex-shrink-0 items-center justify-center text-ink-gray-7">
					<FeatherIcon :name="bell === 'muted' ? 'bell-off' : 'bell'" class="h-4 w-4" />
				</span>
				<span class="truncate">{{ bellLabel }}</span>
			</button>
		</div>
		<!-- Two settings that lived in the people list until #2448; they take effect at once. -->
		<div class="space-y-2 border-t border-outline-gray-1 pt-3" data-testid="status-settings">
			<label class="flex cursor-pointer items-start gap-2 text-xs text-ink-gray-6">
				<input
					type="checkbox"
					class="mt-0.5 rounded"
					:checked="autoCockpit"
					data-testid="auto-cockpit"
					@change="$emit('auto-cockpit', $event.target.checked)"
				/>
				<span>
					<span class="font-medium text-ink-gray-8">{{ __("Open cockpits in their spaces") }}</span><br />
					{{ __("Stopping in a cockpit space opens that cockpit.") }}
				</span>
			</label>
			<label class="flex cursor-pointer items-start gap-2 text-xs text-ink-gray-6">
				<input
					type="checkbox"
					class="mt-0.5 rounded"
					:checked="hideDetails"
					data-testid="hide-details"
					@change="$emit('hide', $event.target.checked)"
				/>
				<span>
					<span class="font-medium text-ink-gray-8">{{ __("Hide my details") }}</span><br />
					{{ __("Others then only see that you are online, not where or on what.") }}
				</span>
			</label>
			<!-- Guests see me as an anonymous figure with a phamos mark, unless I switch this on (#2443). -->
			<label v-if="onNameToGuests" class="flex cursor-pointer items-start gap-2 text-xs text-ink-gray-6">
				<input
					type="checkbox"
					class="mt-0.5 rounded"
					:checked="nameToGuests"
					data-testid="status-name-to-guests"
					@change="onNameToGuests($event.target.checked)"
				/>
				<span>
					<span class="font-medium text-ink-gray-8">{{ __("Show my name and photo to guests") }}</span><br />
					{{ __("Website visitors without an account see them while you are near them on the map.") }}
				</span>
			</label>
		</div>
	</div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { Button, FeatherIcon, FormControl } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import FlagIcon from "./FlagIcon.vue"
import { fromLocalInput, myZone, toLocalInput, tomorrowAt } from "../utils/ophiceTime.js"

const props = defineProps({
	/** My current status or null */
	status: { type: Object, default: null },
	/** async ({ kind, note, until, tz }) => void; throws with a readable message */
	onSave: { type: Function, required: true },
	/** Cockpit spaces open their cockpit when I stop inside (#2076). */
	autoCockpit: { type: Boolean, default: true },
	/** Others only see that I am online (#2063). */
	hideDetails: { type: Boolean, default: false },
	/** Guests see my name and photo (#2443). */
	nameToGuests: { type: Boolean, default: false },
	/** (on) => void; without it the switch is not shown. */
	onNameToGuests: { type: Function, default: null },
	/** Where I clicked my chip, window px: the dialog opens beside it, inside the window */
	at: { type: Object, default: () => ({ x: 0, y: 0 }) },
	/** My planted flag (#2130), or null, and how it looks while it is not on the map */
	flag: { type: Object, default: null },
	flagLook: { type: Object, default: () => ({ color: "red", pattern: "plain" }) },
	/** The encounter alert (#2135): "ask", "on", "blocked" or "muted", and its tooltip */
	bell: { type: String, default: "ask" },
	bellTitle: { type: String, default: "" },
})
const emit = defineEmits(["close", "auto-cockpit", "hide", "flag-place", "flag-drag", "bell"])

// Beside my chip and always whole in the window: its height changes with the timer and the status.
const card = ref(null)
const height = ref(600)
let observer = null
onMounted(() => {
	if (typeof ResizeObserver === "undefined") return
	observer = new ResizeObserver(() => (height.value = card.value?.offsetHeight || height.value))
	observer.observe(card.value)
})
onBeforeUnmount(() => observer?.disconnect())
const place = computed(() => ({
	left: `max(8px, min(${props.at.x + 12}px, 100vw - 20rem - 16px))`,
	top: `max(8px, min(${props.at.y + 12}px, 100vh - ${height.value + 8}px))`,
}))

// Dragging my flag onto the map (#2130): the dialog lets the map below it take the drop. Not before
// the drag has begun: the browser would cancel it.
const draggingFlag = ref(false)
function onFlagDragStart(event) {
	event.dataTransfer?.setData("text/x-ophice-flag", "1")
	if (event.dataTransfer) event.dataTransfer.effectAllowed = "move"
	emit("flag-drag", true)
	setTimeout(() => (draggingFlag.value = true))
}
function onFlagDragEnd() {
	draggingFlag.value = false
	emit("flag-drag", false)
}
const bellLabel = computed(
	() =>
		({
			ask: __("Allow chat notifications"),
			on: __("Chat notifications on"),
			blocked: __("Chat sound on"),
			muted: __("Chat notifications muted"),
		})[props.bell]
)

const options = [
	{ kind: "", icon: "check-circle", label: __("Available") },
	{ kind: "brb", icon: "coffee", label: __("Be right back") },
	{ kind: "away", icon: "moon", label: __("Away") },
]
const zone = myZone()
const inMinutes = (minutes) => () => {
	const d = new Date(Date.now() + minutes * 60000)
	// Whole quarter hours read better.
	d.setMinutes(Math.ceil(d.getMinutes() / 15) * 15, 0, 0)
	return d
}
const quicks = [
	{ label: __("30 min"), at: inMinutes(30) },
	{ label: __("1 hour"), at: inMinutes(60) },
	{ label: __("2 hours"), at: inMinutes(120) },
	{ label: __("Tomorrow 9:00"), at: () => tomorrowAt(9) },
]

const kind = ref(props.status?.kind || "")
const note = ref(props.status?.note || "")
const backAt = ref(toLocalInput(props.status?.until ? new Date(props.status.until) : inMinutes(60)()))
const minInput = computed(() => toLocalInput(new Date()))
const busy = ref(false)
const error = ref("")

// The note gets the keyboard, so typing never walks the chip around.
const root = ref(null)
function focusFirst() {
	nextTick(() => (root.value?.querySelector("input") || root.value?.querySelector("button"))?.focus())
}
watch(kind, focusFirst)
onMounted(focusFirst)

async function save() {
	error.value = ""
	let until = ""
	if (kind.value === "away") {
		// The input is on the viewer's clock (their Frappe time zone); toISOString() makes it UTC.
		const date = fromLocalInput(backAt.value)
		if (!date || Number.isNaN(date.getTime())) {
			error.value = __("Please say when you will be back.")
			return
		}
		until = date.toISOString()
	}
	busy.value = true
	try {
		await props.onSave({ kind: kind.value, note: kind.value ? note.value : "", until, tz: zone })
		emit("close")
	} catch (e) {
		error.value = e?.message || __("The status could not be set.")
	} finally {
		busy.value = false
	}
}
</script>
