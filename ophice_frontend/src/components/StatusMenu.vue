<template>
	<div
		class="max-h-[calc(100vh-1rem)] w-[36rem] max-w-[calc(100vw-1rem)] space-y-3 overflow-y-auto rounded-xl border border-outline-gray-2 bg-surface-white p-3 text-sm text-ink-gray-9 shadow-xl"
		role="dialog"
		:aria-label="__('My status')"
		data-testid="status-menu"
		@keydown.esc.stop.prevent="$emit('close')"
		@keydown="onKey"
	>
		<!--
			My status (#2053): available, be right back, or away until a time. From my own chip, my
			timesheet timer comes first (#2101, the `top` slot). This comment stays inside the root
			element: one before it makes the component a fragment in dev builds, and Ophice.vue
			measures `$el` to place the menu (#2292).
		-->
		<template v-if="$slots.top">
			<slot name="top" />
			<div class="border-t border-outline-gray-1" />
		</template>
		<div ref="root" class="space-y-3">
			<div v-if="$slots.top" class="text-xs font-medium text-ink-gray-5">{{ __("Availability") }}</div>
			<!-- A tile picks the status; "Set status", Enter or Ctrl/Cmd+S sets it (#2292). Nothing is saved before. -->
			<div class="grid grid-cols-3 gap-1 rounded-lg bg-surface-gray-2 p-1">
				<button
					v-for="option in options"
					:key="option.kind"
					type="button"
					class="flex h-full flex-col items-center justify-center gap-2 rounded-md px-2 py-3 text-center text-xs"
					:class="kind === option.kind ? 'bg-surface-white text-ink-gray-9 shadow-sm' : 'text-ink-gray-6 hover:bg-surface-gray-3 hover:text-ink-gray-8'"
					:aria-pressed="kind === option.kind"
					:aria-label="`${option.label}: ${option.mode}`"
					:title="option.mode"
					:disabled="busy"
					:data-testid="`status-${option.kind || 'available'}`"
					@click="pick(option)"
					@keydown.enter.prevent="pickAndSet(option)"
				>
					<span class="flex items-center gap-1.5" :class="{ 'font-medium': kind === option.kind }">
						<FeatherIcon :name="option.icon" class="h-4 w-4 flex-shrink-0" />
						{{ option.label }}
					</span>
					<!-- What being approached means in this status (#2292); the words are at the bottom. -->
					<span class="flex items-center gap-3 opacity-70" :data-testid="`status-mode-${option.kind || 'available'}`">
						<FeatherIcon v-for="icon in statusModeIcons(option.kind)" :key="icon" :name="icon" class="h-4 w-4" />
					</span>
				</button>
			</div>
			<!--
				Fixed size (#2292): every status keeps the room of the biggest one (Away), so the menu
				stays calm when switching. Parts a status doesn't use are invisible, not removed.
			-->
			<form class="grid gap-3 sm:grid-cols-2 sm:gap-4" :class="{ invisible: !kind }" @submit.prevent="save({ close: true })">
				<!-- Left: the note and my recent notes. Right: Away's return time, or Be right back's hint. -->
				<div class="min-w-0 space-y-2">
				<!-- ↓ from the note goes to my recent notes (#2292). -->
				<div @keydown.down.prevent="focusRecent(0)">
					<FormControl
						v-model="note"
						:label="__('Note')"
						:placeholder="kind === 'away' ? __('Doctor\'s appointment') : __('Getting a coffee')"
						:maxlength="140"
					/>
				</div>
				<!--
					My notes for this status (#2292): pinned first (they stay), then recent, nine at most.
					One click, or ← → and Enter, sets one again; the pin icon (or P on a note) pins or unpins it.
					Always three rows high, so the menu keeps its size.
				-->
				<div class="flex h-[4.75rem] flex-wrap content-start gap-1 overflow-y-auto" role="group" :aria-label="__('Recent notes')" data-testid="status-recent-notes">
					<span
						v-for="(item, index) in recent"
						:key="item.text"
						class="group flex max-w-full items-center rounded-full text-xs"
						:class="item.pinned ? 'bg-surface-gray-3 text-ink-gray-8' : 'bg-surface-gray-2 text-ink-gray-7'"
					>
						<button
							:ref="(el) => (recentRefs[index] = el)"
							type="button"
							class="truncate rounded-l-full py-0.5 pl-2 pr-1 hover:text-ink-gray-9 focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
							:title="item.pinned ? __('{0} (pinned, P unpins)', [item.text]) : __('{0} (P pins it)', [item.text])"
							:disabled="busy"
							:data-testid="item.pinned ? 'status-note-pinned' : 'status-note'"
							@click="useNote(item.text)"
							@keydown="onRecentKey($event, index, item)"
						>
							{{ item.text }}
						</button>
						<button
							type="button"
							tabindex="-1"
							class="rounded-r-full py-0.5 pl-0.5 pr-1.5"
							:class="item.pinned ? 'text-ink-gray-7' : 'text-ink-gray-4 hover:text-ink-gray-7'"
							:aria-label="item.pinned ? __('Unpin') : __('Pin')"
							:title="item.pinned ? __('Unpin') : __('Pin: stays; new notes never push it out')"
							:data-testid="item.pinned ? 'status-note-unpin' : 'status-note-pin'"
							@click="togglePin(item)"
						>
							<!-- A push pin; Feather has none, so this is Lucide's "pin" (ISC licence), filled when pinned. -->
							<svg
								viewBox="0 0 24 24"
								class="h-3 w-3"
								:fill="item.pinned ? 'currentColor' : 'none'"
								stroke="currentColor"
								stroke-width="2"
								stroke-linecap="round"
								stroke-linejoin="round"
								aria-hidden="true"
							>
								<line x1="12" x2="12" y1="17" y2="22" />
								<path d="M5 17h14v-1.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1v4.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24Z" />
							</svg>
						</button>
					</span>
				</div>
				</div>
				<!-- Away's return time and Be right back's hint share one place; the cell is as tall as Away's part. -->
				<div class="grid">
					<div class="space-y-1.5 [grid-area:1/1]" :class="{ invisible: kind !== 'away' }">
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
					<p class="text-xs text-ink-gray-5 [grid-area:1/1]" :class="{ invisible: kind !== 'brb' }">
						{{ __("Shown above your chip until you move again.") }}
					</p>
				</div>
				<button type="submit" class="hidden" />
			</form>
			<!-- What the chosen status means when someone walks up (#2292). Two lines high, so the menu keeps its size. -->
			<p class="min-h-[2.5rem] border-t border-outline-gray-1 pt-2 text-xs text-ink-gray-6" data-testid="status-mode-text">
				{{ selected.mode }}
			</p>
			<p class="min-h-[1rem] text-xs text-ink-red-4">{{ error }}</p>
			<div class="flex items-center justify-end gap-2">
				<span class="mr-auto text-xs text-ink-gray-5">{{ __("Enter or {0}+S sets it, Esc closes.", [saveModifier]) }}</span>
				<Button variant="ghost" @click="$emit('close')">{{ __("Cancel") }}</Button>
				<Button variant="solid" :loading="busy" data-testid="status-save" @click="save({ close: true })">{{ __("Set status") }}</Button>
			</div>
		</div>
	</div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from "vue"
import { Button, call, FeatherIcon, FormControl } from "frappe-ui"
import { isSaveKey } from "@spa/utils/shortcuts.js"
import { __ } from "@spa/utils/i18n.js"
import { fromLocalInput, myZone, toLocalInput, tomorrowAt } from "../utils/ophiceTime.js"
import { statusModeIcons } from "../utils/statusModes.js"

const props = defineProps({
	/** My current status or null */
	status: { type: Object, default: null },
	/** async ({ kind, note, until, tz }) => void; throws with a readable message */
	onSave: { type: Function, required: true },
})
const emit = defineEmits(["close"])

// mode: what happens when someone walks up to me in this status (#2292).
const options = [
	{
		kind: "",
		icon: "check-circle",
		label: __("Available"),
		mode: __("Others can walk up to you. Your microphone and camera are on right away."),
	},
	{
		kind: "brb",
		icon: "coffee",
		label: __("Be right back"),
		mode: __("Others can walk up to you. You join muted and turn microphone and camera on yourself."),
	},
	{
		kind: "away",
		icon: "moon",
		label: __("Away"),
		mode: __("Nobody can walk up to you or call you."),
	},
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
	// A status with a note: the note field; Available: its tile (the form is invisible then).
	nextTick(() => (kind.value ? root.value?.querySelector("input") : root.value?.querySelector("button"))?.focus())
}
watch(kind, focusFirst)
onMounted(focusFirst)

// My notes per status (#2292): pinned first, then recent, nine at most; shown right away under the note field.
// Same as NOTES_SHOWN in phamos/api/ophice.py; the server list is the truth, this only keeps the
// list right between a save and the next load.
const NOTES_SHOWN = 9
const recentNotes = ref({})
const recent = computed(() => recentNotes.value[kind.value] || [])
const selected = computed(() => options.find((option) => option.kind === kind.value) || options[0])
const recentRefs = []
onMounted(async () => {
	try {
		recentNotes.value = (await call("phamos.api.ophice.get_recent_notes")) || {}
	} catch {
		recentNotes.value = {}
	}
})

function focusRecent(index) {
	recentRefs[Math.max(0, Math.min(index, recent.value.length - 1))]?.focus()
}

/** ← → move between notes, ↑ goes back to the note field, P pins or unpins; Enter and Space click (native). */
function onRecentKey(event, index, item) {
	if (event.key === "ArrowRight" || event.key === "ArrowDown") focusRecent(index + 1)
	else if (event.key === "ArrowLeft") focusRecent(index - 1)
	else if (event.key === "ArrowUp") root.value?.querySelector("input")?.focus()
	else if (event.key.toLowerCase() === "p" && !event.metaKey && !event.ctrlKey && !event.altKey) togglePin(item, index)
	else return
	event.preventDefault()
}

/** Pin a note (it stays, new ones never push it out) or unpin it (#2292). Saved at once. */
async function togglePin(item, index = null) {
	error.value = ""
	try {
		recentNotes.value =
			(await call("phamos.api.ophice.pin_note", { kind: kind.value, note: item.text, pinned: item.pinned ? 0 : 1 })) || {}
		// Keyboard: stay on the same note where it moved to.
		if (index !== null) {
			await nextTick()
			focusRecent(recent.value.findIndex((n) => n.text === item.text))
		}
	} catch (e) {
		error.value = e?.messages?.[0] || e?.message || __("The note could not be pinned.")
	}
}

/** A recent note: set it and save, like typing it and pressing Enter (a deliberate pick). */
function useNote(text) {
	note.value = text
	return save({ close: true })
}

/** After a status was set: its note goes first among the recent ones (pinned ones stay first). */
function rememberNote() {
	const text = note.value.trim()
	if (!kind.value || !text) return
	const same = (n) => n.text.toLocaleLowerCase() === text.toLocaleLowerCase()
	const pinned = recent.value.filter((n) => n.pinned)
	const rest = recent.value.filter((n) => !n.pinned && !same(n))
	const fresh = pinned.some(same) ? [] : [{ text, pinned: false }]
	recentNotes.value = { ...recentNotes.value, [kind.value]: [...pinned, ...fresh, ...rest].slice(0, NOTES_SHOWN) }
}

// The key the hint names: ⌘ on a Mac, Ctrl elsewhere.
const saveModifier = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent) ? "⌘" : "Ctrl"

/** A tile picks the status; nothing is saved until "Set status", Enter or Ctrl/Cmd+S (#2292). */
function pick(option) {
	kind.value = option.kind
}

/** Enter on a tile picks it and sets it, as the hint says (a click only picks). */
function pickAndSet(option) {
	kind.value = option.kind
	return save({ close: true })
}

/** Ctrl/Cmd+S sets the status, as everywhere in the cockpits (#2032). Keys pressed in the menu stay
 * in it: the map listens on the window, and arrows here move between notes, not my chip. */
function onKey(event) {
	event.stopPropagation()
	if (!isSaveKey(event)) return
	event.preventDefault()
	save({ close: true })
}

async function save({ close = false } = {}) {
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
		rememberNote()
		if (close) emit("close")
	} catch (e) {
		error.value = e?.message || __("The status could not be set.")
	} finally {
		busy.value = false
	}
}
</script>

<style scoped>
/* Opened from a chip (#2292): grows out of the click; transform-origin is set where it is placed. */
.status-menu-pop {
	animation: status-menu-pop 140ms ease-out;
}
@keyframes status-menu-pop {
	from {
		opacity: 0;
		transform: scale(0.92);
	}
}
@media (prefers-reduced-motion: reduce) {
	.status-menu-pop {
		animation: none;
	}
}
</style>
