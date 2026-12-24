<template>
	<!--
		The dialog on my own chip (#2490): my status, my day (the default slot: appointments, GitLab),
		the way to the Personal Cockpit for everything bigger, my flag, notifications and switches
		(#2448). All on one sheet, nothing folded, and everything works with one click (PM,
		2026-12-23). My timer and priorities are on the map: TimerMenu, TodayMenu.
	-->
	<div
		ref="card"
		class="ophice-card fixed flex max-h-[calc(100vh-1rem)] w-80 flex-col text-sm text-ink-gray-9 outline-none"
		:class="{ 'pointer-events-none opacity-20': draggingFlag, 'opacity-90': dragging }"
		:style="style || place"
		role="dialog"
		:aria-label="__('You')"
		tabindex="-1"
		data-testid="status-menu"
		@keydown="spacePresses"
		@keydown.esc.stop.prevent="$emit('close')"
		@click="letGo($event, card)"
	>
		<header
			class="flex flex-shrink-0 cursor-grab touch-none select-none items-center gap-2 px-3 pb-2 pt-3"
			:class="{ 'cursor-grabbing': dragging }"
			:title="__('Drag to move, double-click to put it back')"
			data-testid="status-menu-handle"
			@pointerdown="start"
			@dblclick="$event.target.closest('button') || reset()"
		>
			<UserAvatar v-if="me" :name="me.user" :label="me.full_name" :image="me.user_image" size="md" />
			<div class="min-w-0 flex-1 truncate font-medium">{{ me?.full_name || __("You") }}</div>
			<button type="button" class="status-menu__close" :title="__('Close')" :aria-label="__('Close')" data-testid="status-close" @click="$emit('close')">
				<FeatherIcon name="x" class="h-4 w-4" />
			</button>
		</header>
		<div class="min-h-0 space-y-2.5 overflow-y-auto px-3 pb-3">
			<!-- A click sets it; note and time can follow and are saved as they are changed. -->
			<div ref="root" class="space-y-2" data-testid="status-edit">
				<div class="flex gap-1 rounded-lg bg-surface-gray-2 p-1">
					<button
						v-for="option in options"
						:key="option.kind"
						type="button"
						class="flex flex-1 items-center justify-center gap-1 whitespace-nowrap rounded-md px-1 py-1 text-xs"
						:class="kind === option.kind ? 'bg-surface-white font-medium text-ink-gray-9 shadow-sm' : 'text-ink-gray-6 hover:text-ink-gray-8'"
						:aria-pressed="kind === option.kind"
						:aria-label="`${option.label}: ${option.approached}`"
						:title="option.approached"
						:data-testid="`status-${option.kind || 'available'}`"
						@click="choose(option.kind)"
					>
						<FeatherIcon :name="option.icon" class="h-3.5 w-3.5 flex-shrink-0" />
						{{ option.label }}
					</button>
				</div>
				<template v-if="kind">
					<input
						v-model="note"
						type="text"
						maxlength="140"
						class="form-input h-7 w-full rounded border-outline-gray-2 bg-surface-gray-2 text-sm text-ink-gray-9"
						:placeholder="kind === 'away' ? __('Out for lunch') : __('Getting a coffee')"
						:aria-label="__('Note')"
						data-testid="status-note"
						@input="typed"
						@change="save"
					/>
					<div v-if="kind === 'away'" class="flex flex-wrap items-center gap-1" :title="__('Your time zone: {0}. Everyone sees the time on their own clock.', [zone || '?'])">
						<label class="text-xs text-ink-gray-6" for="ophice-back-at">{{ __("Back at") }}</label>
						<input
							id="ophice-back-at"
							v-model="backAt"
							type="datetime-local"
							:min="minInput"
							class="form-input h-7 min-w-0 flex-1 rounded border-outline-gray-2 bg-surface-gray-2 text-sm text-ink-gray-9"
							data-testid="status-back-at"
							@input="saveSoon"
						/>
						<div class="flex w-full gap-1">
							<button
								v-for="quick in quicks"
								:key="quick.label"
								type="button"
								class="whitespace-nowrap rounded-full bg-surface-gray-2 px-2 py-0.5 text-xs text-ink-gray-7 hover:bg-surface-gray-3"
								@click="backIn(quick)"
							>
								{{ quick.label }}
							</button>
						</div>
					</div>
				</template>
				<p v-if="error" class="text-xs text-ink-red-4" role="alert">{{ error }}</p>
			</div>
			<div v-if="$slots.default" class="status-menu__day space-y-2.5"><slot /></div>
			<div v-if="cockpit" class="border-t border-outline-gray-1 pt-1.5">
				<button
					type="button"
					class="-mx-1.5 flex w-[calc(100%+0.75rem)] items-center gap-2 rounded-lg px-1.5 py-1 text-left font-medium hover:bg-surface-gray-2"
					data-testid="open-personal-cockpit"
					@click="$emit('cockpit', cockpit)"
				>
					<img v-if="cockpit.logo" :src="cockpit.logo" alt="" class="h-6 w-6 flex-shrink-0 rounded" />
					<span class="min-w-0 flex-1 truncate">{{ __("Open {0}", [cockpit.title]) }}</span>
					<FeatherIcon name="arrow-right" class="h-4 w-4 flex-shrink-0 text-ink-gray-5" />
				</button>
			</div>
			<div class="border-t border-outline-gray-1 pt-1.5 text-xs text-ink-gray-8">
				<div class="-mx-1.5">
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
					<!-- They take effect at once; what each one means is in its tooltip. -->
					<div data-testid="status-settings">
						<label
							v-for="item in switches"
							:key="item.id"
							class="flex cursor-pointer items-center gap-2 rounded-md px-1.5 py-1 hover:bg-surface-gray-2"
							:title="item.help"
						>
							<span class="flex h-5 w-5 flex-shrink-0 items-center justify-center">
								<input type="checkbox" class="rounded border-outline-gray-4" :class="{ 'bg-surface-white': !item.on }" :checked="item.on" :data-testid="item.id" @change="item.set($event.target.checked)" />
							</span>
							<span class="truncate">{{ item.label }}</span>
						</label>
					</div>
				</div>
			</div>
		</div>
	</div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { FeatherIcon } from "frappe-ui"
import UserAvatar from "@spa/components/UserAvatar.vue"
import { __ } from "@spa/utils/i18n.js"
import { notify } from "@spa/utils/notify.js"
import { letGo, spacePresses } from "../utils/cardKeys.js"
import { inOrder } from "../utils/inOrder.js"
import FlagIcon from "./FlagIcon.vue"
import { useMovable } from "../composables/useMovable.js"
import { fromLocalInput, myZone, toLocalInput, tomorrowAt } from "../utils/ophiceTime.js"

const props = defineProps({
	/** { user, full_name, user_image } */
	me: { type: Object, default: null },
	/** The Personal Cockpit ({ route, title, logo }), or null when I may not open it */
	cockpit: { type: Object, default: null },
	/** My current status or null */
	status: { type: Object, default: null },
	/** async ({ kind, note, until, tz }) => void; throws with a readable message. The dialog stays open. */
	onSave: { type: Function, required: true },
	/** Cockpit spaces open their cockpit when I stop inside (#2076). */
	autoCockpit: { type: Boolean, default: true },
	/** Others only see that I am online (#2063). */
	hideDetails: { type: Boolean, default: false },
	/** Guests see my name and photo (#2443). */
	nameToGuests: { type: Boolean, default: false },
	/** (on) => void; without it the switch is not shown. */
	onNameToGuests: { type: Function, default: null },
	/** The timer's menu reminds me of my timer (#2494) */
	timerReminders: { type: Boolean, default: false },
	/** (on) => void; without it (no active Employee, no timer) the switch is not shown. */
	onTimerReminders: { type: Function, default: null },
	/** Where I clicked my chip, window px: the menu opens beside it, inside the window */
	at: { type: Object, default: () => ({ x: 0, y: 0 }) },
	/** What the menus take at the right of the window, px */
	rightInset: { type: Number, default: 0 },
	/** My planted flag (#2130), or null, and how it looks while it is not on the map */
	flag: { type: Object, default: null },
	flagLook: { type: Object, default: () => ({ color: "red", pattern: "plain" }) },
	/** The encounter alert (#2135): "ask", "on", "blocked" or "muted", and its tooltip */
	bell: { type: String, default: "ask" },
	bellTitle: { type: String, default: "" },
	/** I see the whole map (#2090). */
	fogLifted: { type: Boolean, default: false },
	/** (on) => void; without it (no fog on this site) the switch is not shown. */
	onFogLifted: { type: Function, default: null },
})
const emit = defineEmits(["close", "auto-cockpit", "hide", "flag-place", "flag-drag", "bell", "cockpit"])

// Beside my chip and always whole in the window: its height changes with what is chosen. Dragged by
// its header it stays where it was put, in this browser.
const card = ref(null)
const { style, dragging, start, reset } = useMovable("phamos_ophice_my_dialog", card, { fixed: true })
const height = ref(600)
let observer = null
onMounted(() => {
	if (typeof ResizeObserver === "undefined") return
	observer = new ResizeObserver(() => (height.value = card.value?.offsetHeight || height.value))
	observer.observe(card.value)
})
onBeforeUnmount(() => observer?.disconnect())
// Right of my chip, or left of it where it would cover the menus at the right (my timer and my
// priorities stay in view); without room on either side it lies over them.
const WIDTH = 320
const place = computed(() => {
	const { x, y } = props.at
	const right = x + 12
	const left = x - 12 - WIDTH
	const free = (typeof window === "undefined" ? Infinity : window.innerWidth) - props.rightInset - 8
	const wanted = right + WIDTH > free && left >= 8 ? left : right
	return { left: `max(8px, min(${wanted}px, 100vw - ${WIDTH + 16}px))`, top: `max(8px, min(${y + 12}px, 100vh - ${height.value + 8}px))` }
})

// Dragging my flag onto the map (#2130): the menu lets the map below it take the drop. Not before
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

// `approached`: what happens when someone walks up to me in this status (#2292), as the tooltip.
const options = [
	{ kind: "", icon: "check-circle", label: __("Available"), approached: __("Others can walk up to you. Your microphone and camera are on right away.") },
	{ kind: "brb", icon: "coffee", label: __("Be right back"), approached: __("Others can walk up to you. You join muted and turn microphone and camera on yourself.") },
	{ kind: "away", icon: "moon", label: __("Away"), approached: __("Nobody can walk up to you or call you.") },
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
const error = ref("")

const root = ref(null)
/** One click sets it: away for an hour until I say otherwise. */
function choose(next) {
	if (next === kind.value) return
	kind.value = next
	note.value = ""
	backAt.value = toLocalInput(inMinutes(60)())
	save()
	// The note gets the keyboard, so typing never walks the chip around.
	if (next) nextTick(() => root.value?.querySelector("input")?.focus())
}
function backIn(quick) {
	backAt.value = toLocalInput(quick.at())
	save()
}
// A date is typed in parts: only the finished one is sent.
let soon = null
let unsaved = false
function typed() {
	unsaved = true
}
function saveSoon() {
	typed()
	clearTimeout(soon)
	soon = setTimeout(save, 800)
}
// Closed right after typing (Esc, X, a click on the map): that counts too.
let closed = false
onBeforeUnmount(() => {
	closed = true
	if (unsaved) save()
	else clearTimeout(soon)
})
/** What went wrong, in the dialog. Once it is closed nobody would see it there: a message instead. */
function fail(message) {
	if (closed) notify.error(message)
	else error.value = message
}
// Moving my chip, or another tab of mine, can change the status while this is open. Not while a save
// is on its way: what an older one brings back would undo a newer click.
let saving = 0
watch(
	() => props.status,
	(now) => {
		if (saving) return
		kind.value = now?.kind || ""
		if (unsaved) return // I am typing
		note.value = now?.note || ""
		if (now?.until) backAt.value = toLocalInput(new Date(now.until))
	}
)
// Esc closes it right away.
onMounted(() => card.value?.focus({ preventScroll: true }))

// One after the other: a note saved by the click on "Away" must not arrive after it.
const send = inOrder((values) => props.onSave(values))
async function save() {
	clearTimeout(soon)
	unsaved = false
	error.value = ""
	let until = ""
	if (kind.value === "away") {
		// The input is on the viewer's clock (their Frappe time zone); toISOString() makes it UTC.
		const date = fromLocalInput(backAt.value)
		if (!date || Number.isNaN(date.getTime())) {
			fail(__("Please say when you will be back."))
			return
		}
		until = date.toISOString()
	}
	saving++
	let failed = null
	try {
		await send({ kind: kind.value, note: kind.value ? note.value : "", until, tz: zone })
	} catch (e) {
		failed = e?.message || __("The status could not be set.")
	}
	saving--
	// A newer save sends everything again, so only the newest one counts.
	if (!failed || saving) return
	fail(failed)
	// The buttons show what is stored.
	kind.value = props.status?.kind || ""
}

const switches = computed(() =>
	[
		{
			id: "auto-cockpit",
			on: props.autoCockpit,
			set: (on) => emit("auto-cockpit", on),
			label: __("Open cockpits in their spaces"),
			help: __("Stopping in a cockpit space opens that cockpit."),
		},
		{
			id: "hide-details",
			on: props.hideDetails,
			set: (on) => emit("hide", on),
			label: __("Hide my details"),
			help: __("Others then only see that you are online, not where or on what."),
		},
		props.onTimerReminders && {
			id: "timer-reminders",
			on: props.timerReminders,
			set: props.onTimerReminders,
			label: __("Remind me about the timer"),
			help: __("The Timer menu changes its colour when you may have forgotten to start, pause or stop your timer. Only you see it."),
		},
		// Guests see me as an anonymous figure with a phamos mark, unless I switch this on (#2443).
		props.onNameToGuests && {
			id: "status-name-to-guests",
			on: props.nameToGuests,
			set: props.onNameToGuests,
			label: __("Show my name and photo to guests"),
			help: __("Website visitors without an account see them while you are near them on the map."),
		},
		// Fog of war (#2090): see the whole map, or go on discovering it.
		props.onFogLifted && {
			id: "status-fog-lifted",
			on: props.fogLifted,
			set: props.onFogLifted,
			label: __("Lift the fog"),
			help: __("You see the whole map, also where you have not been yet."),
		},
	].filter(Boolean)
)
</script>

<style scoped>
.status-menu__close {
	display: flex;
	flex-shrink: 0;
	align-items: center;
	justify-content: center;
	width: 1.75rem;
	height: 1.75rem;
	border-radius: 0.375rem;
	color: var(--ink-gray-6);
}
.status-menu__close:hover {
	background: var(--surface-gray-2);
	color: var(--ink-gray-9);
}
.status-menu__day > :deep(*) {
	border-top: 1px solid var(--outline-gray-1);
	padding-top: 0.5rem;
}
</style>
