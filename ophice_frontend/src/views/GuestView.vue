<template>
	<!--
		Ophice for guests (#2080, #2082): the public entry at /ophice/guest. A short "I am human"
		check and a name, then the guest is beamed into the guest area. They move only inside it
		and see only it; the rest of the office is blurred. No account, nothing about employees
		elsewhere.
	-->
	<div class="relative h-full min-h-0 overflow-hidden bg-surface-gray-1 text-ink-gray-9" data-testid="guest-view">
		<!-- Before coming in: the check and the name. -->
		<div v-if="!space" class="flex h-full min-h-0 flex-col">
			<header class="flex h-12 flex-shrink-0 items-center gap-3 border-b border-outline-gray-2 bg-surface-white px-5">
				<img :src="OPHICE_ICON" alt="" class="h-6 w-6 rounded-md" />
				<span class="text-base font-semibold tracking-tight">{{ __("phamos Ophice") }}</span>
			</header>
			<main class="flex min-h-0 flex-1 items-center justify-center overflow-y-auto p-6">
				<div class="w-full max-w-md space-y-5 rounded-2xl border border-outline-gray-2 bg-surface-white p-6 shadow-xl">
					<div class="space-y-1">
						<h1 class="text-xl font-semibold">{{ __("Welcome to the phamos Ophice") }}</h1>
						<p class="text-sm text-ink-gray-6">
							{{ info?.open ? __("Come in and meet us in {0}.", [info.title]) : "" }}
						</p>
					</div>

					<p v-if="info && !info.open" class="rounded-lg bg-surface-amber-1 p-3 text-sm text-ink-amber-4" data-testid="guest-closed">
						{{ __("The Ophice is not open to guests at the moment. If someone from phamos invited you, please get in touch with them.") }}
					</p>

					<template v-else-if="info">
						<FormControl
							v-model="name"
							:label="__('Your name')"
							:placeholder="__('First and last name')"
							:maxlength="40"
							autocomplete="name"
							data-testid="guest-name"
						/>

						<!-- "I am human": drag the chip through the entrance (#2082). -->
						<div class="space-y-2">
							<p class="text-sm font-medium">{{ __("Drag your chip to the entrance to come in") }}</p>
							<div
								ref="track"
								class="relative h-14 select-none rounded-xl border border-outline-gray-2 bg-surface-gray-2"
								:class="{ 'opacity-50': !canDrag }"
								data-testid="guest-track"
							>
								<!-- The entrance -->
								<div
									v-if="check"
									class="absolute top-1 flex h-12 w-12 -translate-x-1/2 flex-col items-center justify-center rounded-lg border-2 border-dashed border-outline-gray-4 text-ink-gray-5"
									:style="{ left: `${check.door * 100}%` }"
									aria-hidden="true"
								>
									<FeatherIcon name="log-in" class="h-5 w-5" />
								</div>
								<!-- My chip -->
								<button
									type="button"
									class="absolute top-1 flex h-12 w-12 -translate-x-1/2 touch-none items-center justify-center rounded-full bg-surface-gray-7 text-base font-semibold text-ink-white shadow-lg"
									:class="canDrag ? 'cursor-grab active:cursor-grabbing' : 'cursor-not-allowed'"
									:style="{ left: `${dragX * 100}%` }"
									:aria-label="__('Your chip: drag it to the entrance')"
									:disabled="!canDrag"
									data-testid="guest-chip"
									@pointerdown="startDrag"
									@pointermove="moveDrag"
									@pointerup="endDrag"
									@pointercancel="endDrag"
								>
									{{ initials }}
								</button>
							</div>
							<p v-if="!canDrag" class="text-xs text-ink-gray-5">{{ __("Tell us your name first.") }}</p>
						</div>

						<p v-if="error" class="text-sm text-ink-red-4" data-testid="guest-error">{{ error }}</p>
						<p v-if="entering" class="text-sm text-ink-gray-6">{{ __("Coming in…") }}</p>

						<p class="border-t border-outline-gray-1 pt-3 text-xs text-ink-gray-5">
							{{ privacyText }}
						</p>
					</template>
					<p v-else class="text-sm text-ink-gray-5">{{ __("Loading…") }}</p>
				</div>
			</main>
		</div>

		<!--
			Inside (#2450, #2417 D5): the same full-window map with the same camera as the employees
			have (zoom, pan, pinch, following my chip). The chat, the header and the call float over
			it as cards on the layer scale (#2447). The map is sharp only where I may be.
		-->
		<template v-else>
			<div
				ref="stage"
				class="absolute inset-0 touch-none overflow-hidden"
				data-testid="guest-viewport"
				@pointerdown="onStageDown"
				@pointermove="cam.onPointerMove"
				@pointerup="cam.onPointerUp"
				@pointercancel="cam.onPointerUp"
				@click.capture="cam.onClickCapture"
				@wheel="onStageWheel"
			>
				<div
					class="guest-canvas absolute left-0 top-0"
					:class="{ 'guest-canvas--spring': cam.springing.value, 'guest-canvas--dragging': cam.dragging.value }"
					:style="canvasStyle"
					data-testid="guest-canvas"
				>
					<div class="absolute overflow-hidden rounded-lg" :style="gridStyle" data-testid="guest-map">
						<!-- The office, blurred -->
						<div class="guest-map__layer" :class="{ 'guest-map__layer--blur': !space.open_floor }" aria-hidden="true" />
						<!-- Areas closed to me on the open floor (#2443): outline and lock (no title for guests); walls. -->
						<div
							v-for="wall in shownWalls"
							:key="`wall-${wall.name}`"
							class="guest-wall absolute flex flex-col items-center justify-center gap-1 rounded-md"
							:style="rectStyle(wall)"
							:title="__('Who may enter: {0}', [wall.enter_label])"
							data-testid="guest-wall"
						>
							<FeatherIcon name="lock" class="h-4 w-4 text-white/80" />
							<span v-if="wall.title" class="truncate rounded-full bg-black/70 px-2 py-0.5 text-xs text-white">{{ wall.title }}</span>
						</div>
						<!-- Where I may be, sharp -->
						<div
							v-for="area in shownAreas"
							:key="area.name"
							class="guest-map__layer"
							:style="{ clipPath: clipOf(area) }"
							aria-hidden="true"
						/>
						<div
							v-for="area in shownAreas"
							:key="`frame-${area.name}`"
							class="absolute"
							:class="
								shapeOf(area) === 'Polygon'
									? ''
									: [
											'border-2 border-white/90 shadow-[0_0_14px_rgba(255,255,255,0.7)]',
											shapeOf(area) === 'Ellipse' ? 'rounded-full' : 'rounded-md',
										]
							"
							:style="rectStyle(area)"
							data-testid="guest-area"
						>
							<!-- A polygon (#2144): its outline as SVG. -->
							<svg
								v-if="shapeOf(area) === 'Polygon'"
								class="absolute inset-0 h-full w-full overflow-visible"
								:viewBox="`0 0 ${area.width} ${area.height}`"
								preserveAspectRatio="none"
								aria-hidden="true"
							>
								<polygon :points="svgPoints(area)" class="guest-area-outline" vector-effect="non-scaling-stroke" />
							</svg>
							<span class="absolute -top-6 left-1/2 -translate-x-1/2 whitespace-nowrap rounded-full bg-black/70 px-2 py-0.5 text-xs text-white">
								{{ area.title }}
							</span>
						</div>
						<!-- Fog of war (#2486), under the way to an invite: that always shows. -->
						<MapFog
							v-if="fog.active.value && tile"
							:cleared="fog.cleared.value"
							:canvas="{ x: 0, y: 0, w: space.cols, h: space.rows }"
							:cols="space.cols"
							:rows="space.rows"
							:tile="tile"
						/>
						<!-- The way to the pin (#2084): a dotted line from me, and the pin. -->
						<svg v-if="walkTo" class="pointer-events-none absolute inset-0 h-full w-full" aria-hidden="true">
							<line
								:x1="(me.x + 0.5) * tile"
								:y1="(me.y + 0.5) * tile"
								:x2="(walkTo.x + 0.5) * tile"
								:y2="(walkTo.y + 0.5) * tile"
								class="guest-path"
								stroke-dasharray="2 8"
								stroke-linecap="round"
							/>
						</svg>
						<div v-if="walkTo" class="guest-pin absolute" :style="pinStyle" data-testid="guest-pin">
							<FeatherIcon name="map-pin" class="h-full w-full" />
						</div>
						<!-- The people where I may be -->
						<div
							v-for="other in shownOthers"
							:key="other.user"
							class="guest-chip absolute flex items-center justify-center"
							:style="chipStyle(other)"
							:class="{ 'cursor-pointer': canAsk(other) }"
							:title="other.full_name || (other.staff ? __('Someone from phamos') : __('Another visitor'))"
							data-testid="guest-other"
							@click.stop="canAsk(other) && (askFor = other)"
						>
							<span class="inline-flex" :style="{ transform: `scale(${chipScale})` }">
								<!-- Anonymous unless shown (#2443): no name, no photo; staff carry the phamos mark. -->
								<ChipFigure :user="other.user" :label="other.full_name || '?'" :image="other.user_image" :staff="Boolean(other.staff)" />
							</span>
						</div>
						<div class="guest-chip guest-chip--me absolute flex items-center justify-center" :style="chipStyle(me)" :title="me.full_name" data-testid="guest-me">
							<span v-if="beaming" class="guest-beam" aria-hidden="true" />
							<span class="inline-flex" :class="{ 'guest-drop': beaming }" :style="{ '--chip-scale': chipScale, transform: `scale(${chipScale})` }">
								<ChipFigure :user="me.user" :label="me.full_name" ring :moving="moving" />
							</span>
						</div>
					</div>
				</div>
			</div>

			<!-- The header (#2450): who I am, how long the visit lasts, and ending it. -->
			<header
				:ref="cardInsets.track('header', 'top')"
				class="ophice-card ophice-z-cards absolute left-3 top-3 flex h-10 max-w-[calc(100vw-1.5rem)] items-center gap-2.5 px-3 text-sm"
				data-no-pan
				data-testid="guest-header"
			>
				<img :src="OPHICE_ICON" alt="" class="h-5 w-5 flex-shrink-0 rounded" />
				<span class="hidden font-semibold tracking-tight sm:inline">{{ __("phamos Ophice") }}</span>
				<span class="min-w-0 truncate text-ink-gray-7" :title="me.full_name" data-testid="guest-name-shown">{{ me.full_name }}</span>
				<span v-if="timeLeft" class="flex-shrink-0 text-xs text-ink-gray-5" data-testid="guest-time-left">{{ __("{0} left", [timeLeft]) }}</span>
				<span class="hidden flex-shrink-0 text-xs text-ink-gray-5 xl:inline">· {{ __("Move with WASD or the arrow keys") }}</span>
				<Button
					size="sm"
					:variant="confirmingLeave ? 'solid' : 'subtle'"
					:theme="confirmingLeave ? 'red' : 'gray'"
					class="flex-shrink-0"
					:loading="leaving"
					data-testid="guest-leave"
					@click="endVisit"
				>
					{{ confirmingLeave ? __("Click again to end") : __("End my visit") }}
				</Button>
			</header>

			<!-- The chat of the area I stand in (#2083): a card at the left, at the bottom on a phone. -->
			<!-- A wrapper, not classes on GuestChat: its root starts with a comment (a fragment in dev builds). -->
			<div
				v-if="space.room"
				:ref="cardInsets.track('chat', 'auto')"
				:class="{ 'max-sm:hidden': openTalk }"
				class="ophice-z-cards absolute inset-x-3 bottom-3 flex h-[38%] flex-col rounded-xl shadow-lg sm:inset-x-auto sm:left-3 sm:top-16 sm:h-auto sm:w-[360px] [&>section]:flex-1"
				data-no-pan
			>
				<GuestChat
					:title="space.room.title"
					:messages="space.room.messages"
					:me="me.user"
					:on-send="sendChat"
					ophice-path="/ophice/guest"
				/>
			</div>
			<!-- The meeting of the area I stand in (#2083), where the call was before: top right, under the header. -->
			<div
				v-if="space.room"
				:ref="cardInsets.track('room', 'auto')"
				class="ophice-card ophice-z-cards absolute inset-x-3 top-16 h-[28%] overflow-hidden bg-black sm:left-[384px] sm:right-3 sm:h-[42%]"
				data-no-pan
				data-testid="guest-room"
			>
				<VideoCall
					:key="space.room.area"
					class="h-full"
					fill
					:domain="space.room.jitsi_domain"
					:room="space.room.jitsi_room"
					:display-name="me.full_name"
				/>
			</div>
			<!-- Zoom, as the employees have it (#2089); pinching works on a phone. -->
			<div
				class="ophice-card ophice-z-cards absolute bottom-3 right-3 hidden items-center gap-0.5 p-0.5 text-xs sm:flex"
				data-no-pan
				data-testid="guest-zoom"
			>
				<button type="button" class="guest-zoom__button" :title="__('Zoom out')" @click="cam.zoomBy(1 / 1.25)">
					<FeatherIcon name="minus" class="h-3.5 w-3.5" />
				</button>
				<span class="w-10 text-center tabular-nums text-ink-gray-7" data-testid="guest-zoom-level">{{ Math.round(cam.zoom.value * 100) }} %</span>
				<button type="button" class="guest-zoom__button" :title="__('Zoom in')" @click="cam.zoomBy(1.25)">
					<FeatherIcon name="plus" class="h-3.5 w-3.5" />
				</button>
				<button type="button" class="guest-zoom__button px-1.5" :title="__('Show the whole grid')" @click="cam.fit(me.x, me.y)">
					{{ __("Fit") }}
				</button>
			</div>
			<!-- Another visitor (#2444): ask to talk; nothing happens until they say yes. -->
			<div
				v-if="askFor && !incomingTalk"
				class="guest-free-band ophice-card absolute w-72 max-w-[calc(100vw-1.5rem)] -translate-x-1/2 space-y-2 p-3 text-sm"
				:style="{ zIndex: layer('cards', 3) }"
				data-no-pan
				data-testid="guest-ask"
			>
				<p class="font-medium">{{ __("Another visitor") }}</p>
				<p class="text-xs text-ink-gray-6">{{ __("If they say yes, you both see each other's names and can write to each other.") }}</p>
				<div class="flex justify-end gap-2">
					<Button variant="ghost" @click="askFor = null">{{ __("Cancel") }}</Button>
					<Button variant="solid" :loading="talkBusy" data-testid="guest-ask-talk" @click="askToTalk(askFor)">
						{{ __("Ask to talk") }}
					</Button>
				</div>
			</div>
			<div
				v-if="incomingTalk"
				class="guest-free-band ophice-card absolute w-80 max-w-[calc(100vw-1.5rem)] -translate-x-1/2 space-y-2 p-3 text-sm"
				:style="{ zIndex: layer('cards', 3) }"
				data-no-pan
				role="alertdialog"
				data-testid="guest-talk-request"
			>
				<p class="font-medium">{{ __("Another visitor (not a phamos employee) would like to talk with you.") }}</p>
				<p class="text-xs text-ink-gray-6">{{ __("If you say yes, you both see each other's names and can write to each other. Don't share anything sensitive: the other visitor can copy the chat.") }}</p>
				<div class="flex justify-end gap-2">
					<Button variant="ghost" :loading="talkBusy" data-testid="guest-talk-decline" @click="answerTalk(incomingTalk, 0)">
						{{ __("Decline") }}
					</Button>
					<Button variant="solid" :loading="talkBusy" data-testid="guest-talk-accept" @click="answerTalk(incomingTalk, 1)">
						{{ __("Accept") }}
					</Button>
				</div>
			</div>
			<p
				v-else-if="outgoingTalk"
				class="guest-free-band absolute flex max-w-[calc(100vw-1.5rem)] -translate-x-1/2 items-center gap-2 rounded-full bg-black/75 py-1 pl-3 pr-1 text-xs text-white"
				:style="{ zIndex: layer('cards', 3) }"
				data-no-pan
				data-testid="guest-talk-waiting"
			>
				{{ __("Waiting for the other visitor to answer.") }}
				<button type="button" class="rounded-full px-2 py-0.5 hover:bg-white/20" @click="endTalk(outgoingTalk)">{{ __("Cancel") }}</button>
			</p>
			<!-- A private chat with another visitor (#2444): only the two of them; gone when one ends it. -->
			<div
				v-if="openTalk"
				class="ophice-z-cards absolute inset-x-3 bottom-3 flex h-[38%] flex-col gap-1 sm:inset-x-auto sm:bottom-14 sm:right-3 sm:h-[50%] sm:w-[320px] [&>section]:flex-1 [&>section]:rounded-xl [&>section]:shadow-lg"
				data-no-pan
				data-testid="guest-talk"
			>
				<div class="flex justify-end">
					<Button size="sm" variant="subtle" data-testid="guest-talk-end" @click="endTalk(openTalk)">{{ __("End the talk") }}</Button>
				</div>
				<GuestChat
					:title="__('{0} (another visitor)', [openTalk.other_name])"
					:messages="openTalk.messages"
					:me="me.user"
					:on-send="(text) => sendTalk(openTalk, text)"
					ophice-path="/ophice/guest"
				/>
			</div>
			<!-- An invite to a customer meeting (#2084) -->
			<div
				v-if="space.invite?.status === 'pending'"
				class="guest-free-band ophice-card absolute w-80 max-w-[calc(100vw-1.5rem)] -translate-x-1/2 space-y-2 p-3 text-sm"
				:style="{ zIndex: layer('cards', 2) }"
				data-no-pan
				role="alertdialog"
				data-testid="guest-invite"
			>
				<p class="font-medium">{{ __("{0} invites you to {1}", [space.invite.by_name, space.invite.area_title]) }}</p>
				<p class="text-xs text-ink-gray-6">{{ __("A dotted line will show you the way; your chip walks there by itself. Use the arrow keys to walk yourself.") }}</p>
				<div class="flex justify-end gap-2">
					<Button variant="ghost" :loading="answering === 0" data-testid="guest-invite-decline" @click="answer(0)">
						{{ __("Decline") }}
					</Button>
					<Button variant="solid" :loading="answering === 1" data-testid="guest-invite-accept" @click="answer(1)">
						{{ __("Accept") }}
					</Button>
				</div>
			</div>
			<p
				v-else-if="walkTo"
				class="guest-free-band pointer-events-none absolute max-w-[calc(100vw-1.5rem)] -translate-x-1/2 rounded-full bg-black/75 px-3 py-1 text-xs text-white"
				:style="{ zIndex: layer('cards', 2) }"
			>
				{{ autoWalk ? __("On the way to {0} · arrow keys to walk yourself", [space.invite.area_title]) : __("Follow the dotted line to {0}", [space.invite.area_title]) }}
			</p>
		</template>
	</div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue"
import { atTile, imagePlacement } from "../utils/ophiceView.js"
import { layer } from "../utils/ophiceLayers.js"
import { visitLeft } from "../utils/guestVisit.js"
import { useMapCamera } from "../composables/useMapCamera.js"
import { useCardInsets } from "../composables/useCardInsets.js"
import { clipPath, contains, nearestInside, shapeOf, svgPoints } from "../utils/ophiceShapes.js"
import { throughWalls } from "../utils/ophiceWalls.js"
import { Button, call, FeatherIcon, FormControl, toast } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import ChipFigure from "../components/ChipFigure.vue"
import MapFog from "../components/MapFog.vue"
import { useFog } from "../composables/useFog.js"
import GuestChat from "../components/GuestChat.vue"
import VideoCall from "../components/VideoCall.vue"

const API = "phamos.api.ophice_guest"
// Served by Frappe, not bundled.
const OPHICE_ICON = "/assets/phamos/manifest/ophice-icon-192.png"
const SPEED = 6.6 // tiles per second, as for employees
const AVATAR_PX = 40
const POLL_MS = 1000
const MOVE_EVERY_MS = 150
const GUEST_ZOOM_KEY = "phamos_ophice_guest_zoom"

const info = ref(null)
/** What we do with their data. Talks between visitors (#2444) come with the open floor only. */
const privacyText = computed(() =>
	info.value?.open_floor
		? __("Privacy: we use your name and where your chip stands only for this visit. Chats are not stored for long. Another visitor sees your name only if you both agree to talk; that chat is between the two of you, phamos does not read it, and it is deleted when one of you ends it or leaves. Video runs through Jitsi. Your visit ends when you close this page or click “End my visit”, after 12 hours at the latest.")
		: __("Privacy: we use your name and where your chip stands only for this visit. Chats are not stored for long. Video runs through Jitsi. Your visit ends when you close this page or click “End my visit”, after 12 hours at the latest.")
)
const check = ref(null)
const name = ref("")
const error = ref("")
const entering = ref(false)
const space = ref(null)
const me = reactive({ user: "", full_name: "", x: 0, y: 0 })
const moving = ref(false)
const beaming = ref(false)
const stage = ref(null)
const track = ref(null)
const view = reactive({ width: 0, height: 0 })
const cardInsets = useCardInsets(() => view)

function errorText(e) {
	return e?.messages?.[0] || e?.message || __("Something went wrong. Please try again.")
}

// --- The check

const dragX = ref(0.04)
const canDrag = computed(() => name.value.trim().length >= 2 && !entering.value && Boolean(check.value))
const initials = computed(
	() =>
		name.value
			.trim()
			.split(/\s+/)
			.map((part) => part[0] || "")
			.join("")
			.slice(0, 2)
			.toUpperCase() || "?"
)
let dragging = false
let path = []
let started = 0

async function newCheck() {
	try {
		check.value = await call(`${API}.start_check`)
	} catch (e) {
		error.value = errorText(e)
	}
	dragX.value = 0.04
}

function trackX(event) {
	const box = track.value.getBoundingClientRect()
	return Math.max(0, Math.min(1, (event.clientX - box.left) / box.width))
}

function startDrag(event) {
	if (!canDrag.value) return
	dragging = true
	started = performance.now()
	path = [[dragX.value, 0]]
	error.value = ""
	event.target.setPointerCapture?.(event.pointerId)
}

function moveDrag(event) {
	if (!dragging) return
	dragX.value = trackX(event)
	path.push([Number(dragX.value.toFixed(4)), Math.round(performance.now() - started)])
}

async function endDrag() {
	if (!dragging) return
	dragging = false
	if (Math.abs(dragX.value - check.value.door) > 0.07) {
		error.value = __("Almost: drop your chip right on the entrance.")
		dragX.value = 0.04
		return
	}
	entering.value = true
	try {
		const data = await call(`${API}.enter`, {
			name: name.value.trim(),
			challenge: check.value.challenge,
			x: dragX.value,
			path: JSON.stringify(path.slice(-200)),
		})
		comeIn(data)
	} catch (e) {
		error.value = errorText(e)
		await newCheck()
	} finally {
		entering.value = false
	}
}

// --- Inside

// Fog of war (#2486): what I have cleared and whom I met stays in this page and ends with the visit;
// the next one starts in fog again. Where I arrive and where I am invited to are clear.
const fog = useFog({
	me: () => (space.value ? me : null),
	home: () => (space.value?.areas || []).filter((area) => area.home),
	areas: () => [...(space.value?.areas || []), ...(space.value?.fog?.land ? [space.value.fog.land] : [])],
})
const shownAreas = computed(() => (space.value?.areas || []).filter(fog.shows))
const shownWalls = computed(() => (space.value?.walls || []).filter(fog.shows))
// As for employees: people inside my circle or in the same area as me, and whom I have met.
const shownOthers = computed(() => {
	const others = space.value?.others || []
	if (!fog.active.value) return others
	const mine = (space.value.areas || []).filter((area) => contains(area, me.x + 0.5, me.y + 0.5))
	return others.filter(
		(o) => fog.sees(o) || talks.value.some((t) => t.other === o.user) || mine.some((area) => contains(area, o.x + 0.5, o.y + 0.5))
	)
})
// Met: we stood next to each other. Under the id I saw them with, so someone I met by name in the
// guest area stays anonymous out on the floor.
const MEET_DISTANCE = 2
function meetNearby() {
	for (const other of space.value?.others || []) if (Math.hypot(other.x - me.x, other.y - me.y) < MEET_DISTANCE) fog.meet(other.user)
}

function comeIn(data) {
	space.value = data
	Object.assign(me, data.me)
	fog.start(data.fog)
	if (data.beam_in) {
		beaming.value = true
		setTimeout(() => (beaming.value = false), 1600)
	}
	nextTick(() => {
		measure()
		resizeObserver?.observe(stage.value)
		// Back in after ending a visit: the camera was placed before, centre on my chip again.
		if (cam.isPlaced() && cam.tile.value) {
			cardInsets.measure()
			cam.place(me.x, me.y)
		}
	})
	startLoops()
}

// The same camera as the employees' big map (#2450, #2431): zoom by wheel, pinch or the buttons,
// pan by dragging, my chip followed. The canvas is the grid alone: for guests the background
// stays inside it (blurred outside their areas), so no image goes in.
const cam = useMapCamera({
	view,
	grid: () => ({ cols: space.value?.cols || 40, rows: space.value?.rows || 25 }),
	image: () => null,
	storageKey: GUEST_ZOOM_KEY,
	minTile: 8,
	floorTile: 2,
	fillHeight: true,
	fitWorld: true,
	// Unlike the employees' map, the view may go past the map's edges (as the mini map's does):
	// a guest's world is one small area, and the call card is large, so without this their chip
	// could sit under a card at 100 % with no way to pan it free.
	overscroll: true,
	// Centring and following keep my chip out from under the cards (#2449).
	insets: () => cardInsets.insets,
})
const tile = computed(() => (space.value ? cam.tile.value : 0))
// The first time the map has a size: my chip in the middle of what the cards leave free.
watch(
	() => cam.tile.value,
	(value) => {
		if (!value || !space.value || cam.isPlaced()) return
		// Where the cards are now, so the first centring already keeps clear of them.
		cardInsets.measure()
		cam.place(me.x, me.y)
	},
	// After the render: the cards must be in the page to be measured.
	{ flush: "post" }
)
const canvasStyle = computed(() => ({
	width: `${cam.size.value.width}px`,
	height: `${cam.size.value.height}px`,
	transform: cam.transform.value,
}))

/** A press on the map pans it. The cards lie beside the stage, not in it, so they never pan. */
function onStageDown(event) {
	cam.onPointerDown(event)
}
/** Scroll pans, Ctrl/⌘ + scroll zooms. */
function onStageWheel(event) {
	event.preventDefault()
	cam.onWheel(event)
}

const chipScale = computed(() => (tile.value * 0.8) / AVATAR_PX)

// The background in grid tiles (#2089), drawn in px; for guests it stays inside the grid.
const gridStyle = computed(() => {
	const cols = space.value?.cols || 0
	const rows = space.value?.rows || 0
	const t = tile.value
	const box = imagePlacement(space.value?.background_layout || { fit: true }, space.value?.background_ratio || 0, cols, rows)
	return {
		left: `${cam.origin.value.x}px`,
		top: `${cam.origin.value.y}px`,
		width: `${t * cols}px`,
		height: `${t * rows}px`,
		"--background-image": space.value?.background ? `url("${encodeURI(space.value.background)}")` : "none",
		"--background-size": `${box.width * t}px ${box.height * t}px`,
		"--background-position": `${box.left * t}px ${box.top * t}px`,
	}
})

function rectStyle(area) {
	const t = tile.value
	return { left: `${area.x * t}px`, top: `${area.y * t}px`, width: `${area.width * t}px`, height: `${area.height * t}px` }
}

function clipOf(area) {
	const t = tile.value
	// An ellipse or polygon (#2144) is cut out in its own shape.
	const shaped = clipPath(area, t)
	if (shaped) return shaped
	const right = space.value.cols * t - (area.x + area.width) * t
	const bottom = space.value.rows * t - (area.y + area.height) * t
	return `inset(${area.y * t}px ${right}px ${bottom}px ${area.x * t}px round 6px)`
}

function chipStyle(chip) {
	return {
		width: `${tile.value}px`,
		height: `${tile.value}px`,
		transform: atTile(chip.x, chip.y),
	}
}

/** The nearest spot whose chip centre lies inside one of my areas (the server does the same). */
function clamp(x, y) {
	// The open floor (#2443): anywhere on the grid, but never into an area closed to me.
	const px = x + 0.5
	const py = y + 0.5
	if (space.value?.open_floor) {
		const to = { x: Math.max(0, Math.min(space.value.cols - 1, x)), y: Math.max(0, Math.min(space.value.rows - 1, y)) }
		// On the way to an invite's pin the corridor goes through walls, as on the server.
		const way = space.value.invite?.status === "accepted" ? space.value.invite.corridor : null
		if (way) {
			const [bx, by] = ontoBand(way, to.x + 0.5, to.y + 0.5)
			if (bx === to.x + 0.5 && by === to.y + 0.5) return to
		}
		return throughWalls(space.value.walls || [], me, to)
	}
	const candidates = (space.value?.areas || []).map((area) => nearestInside(area, px, py))
	// The way to the pin (#2084), while it is open: a band along the line.
	const corridor = space.value?.invite?.status === "accepted" ? space.value.invite.corridor : null
	if (corridor) candidates.push(ontoBand(corridor, px, py))
	if (!candidates.length) return { x, y }
	let best = candidates[0]
	for (const c of candidates) {
		if ((c[0] - px) ** 2 + (c[1] - py) ** 2 < (best[0] - px) ** 2 + (best[1] - py) ** 2) best = c
	}
	return { x: best[0] - 0.5, y: best[1] - 0.5 }
}

/** The nearest point within the corridor's radius of its line (as the server does it). */
function ontoBand(corridor, px, py) {
	const [ax, ay] = corridor.from
	const [bx, by] = corridor.to
	const dx = bx - ax
	const dy = by - ay
	const length = dx * dx + dy * dy
	const t = length ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / length)) : 0
	const qx = ax + t * dx
	const qy = ay + t * dy
	const distance = Math.hypot(px - qx, py - qy)
	const radius = corridor.radius || 0.75
	if (distance <= radius) return [px, py]
	return [qx + ((px - qx) * radius) / distance, qy + ((py - qy) * radius) / distance]
}

// --- Invites (#2084): accept, then the chip walks to the pin by itself until a key is pressed.

const answering = ref(null)
const autoWalk = ref(false)
const walkTo = computed(() => (space.value?.invite?.status === "accepted" ? space.value.invite.pin : null))
const pinStyle = computed(() => {
	const t = tile.value
	return { left: `${(walkTo.value.x + 0.1) * t}px`, top: `${(walkTo.value.y - 0.55) * t}px`, width: `${t * 0.8}px`, height: `${t * 0.8}px` }
})

async function answer(accept) {
	answering.value = accept
	try {
		const invite = await call(`${API}.answer_invite`, { accept })
		space.value = { ...space.value, invite }
		autoWalk.value = Boolean(accept)
	} catch (e) {
		toast({ title: errorText(e), icon: "alert-circle" })
	} finally {
		answering.value = null
	}
}

// Keys
const DIRECTIONS = {
	arrowup: [0, -1],
	w: [0, -1],
	arrowdown: [0, 1],
	s: [0, 1],
	arrowleft: [-1, 0],
	a: [-1, 0],
	arrowright: [1, 0],
	d: [1, 0],
}
const held = new Set()
function onKeydown(event) {
	if (!space.value || event.metaKey || event.ctrlKey || event.altKey) return
	if (event.target?.closest?.("input, textarea")) return
	const key = event.key.toLowerCase()
	if (!DIRECTIONS[key]) return
	event.preventDefault()
	held.add(key)
}
function onKeyup(event) {
	held.delete(event.key.toLowerCase())
}

let frame = null
let last = 0
let lastSent = 0
function tickFrame(now) {
	const dt = last ? Math.min(0.05, (now - last) / 1000) : 0
	last = now
	let dx = 0
	let dy = 0
	for (const key of held) {
		dx += DIRECTIONS[key][0]
		dy += DIRECTIONS[key][1]
	}
	let length = Math.hypot(dx, dy)
	// Any key takes over from the walk to the pin (#2084).
	if (length) autoWalk.value = false
	else if (autoWalk.value && walkTo.value) {
		dx = walkTo.value.x - me.x
		dy = walkTo.value.y - me.y
		length = Math.hypot(dx, dy)
		if (length < 0.1) {
			autoWalk.value = false
			length = 0
		} else if (length < SPEED * dt) {
			dx /= SPEED * dt
			dy /= SPEED * dt
			length = Math.hypot(dx, dy)
		}
	}
	const wasMoving = moving.value
	moving.value = length > 0
	// Stopped: the last step goes out too, so the server knows where I really stand.
	if (wasMoving && !length) call(`${API}.guest_move`, { x: me.x, y: me.y }).catch(() => {})
	if (length && dt) {
		const step = Math.min(1, length) / length
		const next = clamp(me.x + dx * step * SPEED * dt, me.y + dy * step * SPEED * dt)
		me.x = next.x
		me.y = next.y
		// My step brings the view back to my chip, also after looking around by hand.
		cam.followChip(me.x, me.y, { dt })
		if (now - lastSent > MOVE_EVERY_MS) {
			lastSent = now
			call(`${API}.guest_move`, { x: me.x, y: me.y }).catch(() => {})
		}
	}
	frame = requestAnimationFrame(tickFrame)
}

/** Write into my area's chat; it shows at once, the next poll brings everyone's. */
// Talks with other visitors (#2444): the server keeps them; the page shows what guest_space says.
const askFor = ref(null)
const talkBusy = ref(false)
const talks = computed(() => space.value?.talks || [])
const incomingTalk = computed(() => talks.value.find((t) => t.status === "pending" && !t.mine) || null)
const outgoingTalk = computed(() => talks.value.find((t) => t.status === "pending" && t.mine) || null)
const openTalk = computed(() => talks.value.find((t) => t.status === "accepted") || null)

/** Another visitor, on the open floor, I am not already talking with (staff are reached through the guest area). */
function canAsk(other) {
	// One talk at a time (the server says the same).
	return Boolean(space.value?.open_floor) && other.guest && !talks.value.length
}

async function talkCall(method, args) {
	talkBusy.value = true
	try {
		return await call(`${API}.${method}`, args)
	} catch (e) {
		toast({ title: errorText(e), icon: "alert-circle" })
		return undefined
	} finally {
		talkBusy.value = false
		askFor.value = null
		poll()
	}
}

const askToTalk = (other) => talkCall("ask_to_talk", { other: other.user })
const answerTalk = (talk, accept) => talkCall("answer_talk", { talk: talk.id, accept })
const endTalk = (talk) => talkCall("end_talk", { talk: talk.id })

async function sendTalk(talk, text) {
	const message = await call(`${API}.talk_send`, { talk: talk.id, text })
	if (!talk.messages.some((m) => m.name === message.name)) talk.messages = [...talk.messages, message]
}

async function sendChat(text) {
	const message = await call(`${API}.guest_send`, { text })
	const room = space.value?.room
	if (room && !room.messages.some((m) => m.name === message.name)) room.messages = [...room.messages, message]
}

let pollTimer = null
async function poll() {
	const visit = visitNo
	try {
		const data = await call(`${API}.guest_space`)
		// The visit ended while this was on its way (End my visit): an old answer brings nothing back.
		if (visit !== visitNo || !space.value) return
		space.value = { ...space.value, ...data, me: undefined }
		meetNearby()
		// The visitor I was about to ask walked out of sight.
		if (askFor.value && !(data.others || []).some((o) => o.user === askFor.value.user)) askFor.value = null
		// The server keeps me inside my areas: follow it when it disagrees (an invite may also widen them).
		if (Math.hypot(data.me.x - me.x, data.me.y - me.y) > 0.75 && !moving.value) {
			me.x = data.me.x
			me.y = data.me.y
			cam.followChip(me.x, me.y, { resume: false })
		}
	} catch (e) {
		if (visit !== visitNo || !space.value) return
		// The visit ended (12 hours, or the session is gone): back to the entrance.
		exitVisit()
		error.value = errorText(e)
		await newCheck()
	}
}

function startLoops() {
	stopLoops()
	visitNo++
	pollTimer = setInterval(poll, POLL_MS)
	frame = requestAnimationFrame(tickFrame)
}
function stopLoops() {
	clearInterval(pollTimer)
	if (frame) cancelAnimationFrame(frame)
	frame = null
}

// The header (#2450): how long the visit still lasts (the server ends it after 12 hours).
const timeLeft = computed(() => visitLeft(space.value?.expires_in))

// Counts visits: an answer that belongs to an ended visit is dropped (poll).
let visitNo = 0
/** Leave the map: no loops, no observer, no keys held; the page shows the entrance. */
function exitVisit() {
	visitNo++
	stopLoops()
	resizeObserver?.disconnect()
	held.clear()
	autoWalk.value = false
	beaming.value = false
	space.value = null
	fog.start(null)
}

const leaving = ref(false)
// A second click ends the visit: one click alone would also end the call (#2450).
const confirmingLeave = ref(false)
let confirmTimer = null
/** End my visit now: my chip leaves the map, and the page is back at the entrance. */
async function endVisit() {
	if (!confirmingLeave.value) {
		confirmingLeave.value = true
		clearTimeout(confirmTimer)
		confirmTimer = setTimeout(() => (confirmingLeave.value = false), 4000)
		return
	}
	clearTimeout(confirmTimer)
	confirmingLeave.value = false
	exitVisit()
	leaving.value = true
	try {
		await call(`${API}.guest_leave`)
	} catch {
		// the presence TTL removes the chip anyway
	} finally {
		leaving.value = false
	}
	// Nothing of the visit stays behind in this browser, not even the zoom.
	try {
		localStorage.removeItem(GUEST_ZOOM_KEY)
	} catch {
		// private window: nothing was stored
	}
	await newCheck()
}

let resizeObserver = null
function measure() {
	if (!stage.value) return
	view.width = stage.value.clientWidth
	view.height = stage.value.clientHeight
}

function leave() {
	if (!space.value) return
	try {
		fetch(`/api/method/${API}.guest_leave`, {
			method: "POST",
			keepalive: true,
			headers: { "X-Frappe-CSRF-Token": window.csrf_token || "" },
		})
	} catch {
		// the presence TTL removes the chip anyway
	}
}

onMounted(async () => {
	resizeObserver = new ResizeObserver(measure)
	window.addEventListener("keydown", onKeydown)
	window.addEventListener("keyup", onKeyup)
	window.addEventListener("blur", releaseKeys)
	window.addEventListener("pagehide", leave)
	try {
		info.value = await call(`${API}.guest_info`)
	} catch (e) {
		error.value = errorText(e)
		return
	}
	// Still inside from before (reload): straight back in.
	try {
		const data = await call(`${API}.guest_space`)
		comeIn(data)
		return
	} catch {
		// no visit yet
	}
	if (info.value.open) await newCheck()
})

function releaseKeys() {
	held.clear()
}

onBeforeUnmount(() => {
	clearTimeout(confirmTimer)
	window.removeEventListener("blur", releaseKeys)
	stopLoops()
	resizeObserver?.disconnect()
	window.removeEventListener("keydown", onKeydown)
	window.removeEventListener("keyup", onKeyup)
	window.removeEventListener("pagehide", leave)
})
</script>

<style scoped>
.guest-area-outline {
	fill: none;
	stroke: rgba(255, 255, 255, 0.9);
	stroke-width: 2px;
	stroke-linejoin: round;
	filter: drop-shadow(0 0 6px rgba(255, 255, 255, 0.7));
}
.guest-wall {
	border: 2px dashed rgba(255, 255, 255, 0.7);
	background: rgba(0, 0, 0, 0.35);
	backdrop-filter: blur(6px);
}
.guest-map__layer {
	position: absolute;
	inset: 0;
	background-image: var(--background-image);
	background-size: var(--background-size, cover);
	background-position: var(--background-position, center);
	background-repeat: no-repeat;
}
/* The office outside my area: blurred and dimmed (#2082). */
.guest-map__layer--blur {
	filter: blur(10px) saturate(0.7) brightness(0.9);
	transform: scale(1.03);
}
.guest-path {
	stroke: #fff;
	stroke-width: 3;
	filter: drop-shadow(0 0 2px rgba(0, 0, 0, 0.8));
	animation: guest-path 900ms linear infinite;
}
@keyframes guest-path {
	to { stroke-dashoffset: -10; }
}
.guest-pin {
	color: rgb(217, 119, 6);
	filter: drop-shadow(0 1px 2px rgba(0, 0, 0, 0.7));
	animation: guest-pin 1200ms ease-in-out infinite;
}
@keyframes guest-pin {
	50% { transform: translateY(-15%); }
}
/* The invite and the walk hint (#2450): in the map's free band, never over the chat. On a phone
   just under the call card (top 4 rem + 28 %), from 640 px on at the bottom, centred right of
   the chat column (384 px). */
.guest-free-band {
	left: 50%;
	top: calc(28% + 4.75rem);
}
@media (min-width: 640px) {
	.guest-free-band {
		left: calc(50% + 192px);
		top: auto;
		bottom: 0.75rem;
	}
}
/* The camera's canvas (#2450), as on the employees' map. */
.guest-canvas {
	will-change: transform;
}
.guest-canvas--dragging {
	cursor: grabbing;
}
.guest-canvas--spring {
	transition: transform 380ms cubic-bezier(0.34, 1.56, 0.64, 1);
}
@media (prefers-reduced-motion: reduce) {
	.guest-canvas--spring {
		transition-duration: 1ms;
	}
}
.guest-zoom__button {
	display: flex;
	align-items: center;
	justify-content: center;
	min-width: 1.5rem;
	height: 1.5rem;
	border-radius: 0.375rem;
	color: var(--ink-gray-7);
}
.guest-zoom__button:hover {
	background: var(--surface-gray-2);
	color: var(--ink-gray-9);
}
.guest-chip {
	top: 0;
	left: 0;
	transition: transform 160ms linear;
	will-change: transform;
}
/* My own chip moves every frame, and the map with it: a glide would trail behind both. */
.guest-chip--me {
	transition: none;
}
.guest-beam {
	position: absolute;
	bottom: 30%;
	left: 50%;
	width: 70%;
	height: 900%;
	pointer-events: none;
	border-radius: 999px 999px 40% 40%;
	background: linear-gradient(to top, rgba(255, 255, 255, 0.95), rgba(186, 230, 253, 0.7) 35%, rgba(186, 230, 253, 0));
	box-shadow: 0 0 24px 8px rgba(186, 230, 253, 0.55);
	transform-origin: bottom center;
	animation: guest-beam 1600ms ease-out forwards;
}
@keyframes guest-beam {
	0% { opacity: 0; transform: translateX(-50%) scaleX(0.2) scaleY(0.3); }
	20% { opacity: 1; transform: translateX(-50%) scaleX(1) scaleY(1); }
	100% { opacity: 0; transform: translateX(-50%) scaleX(0.1) scaleY(1); }
}
.guest-drop {
	animation: guest-drop 1100ms cubic-bezier(0.25, 1.4, 0.5, 1) 250ms both;
}
@keyframes guest-drop {
	0% { opacity: 0; transform: translateY(-160%) scale(calc(var(--chip-scale) * 0.4)); }
	100% { opacity: 1; transform: translateY(0) scale(var(--chip-scale)); }
}
@media (prefers-reduced-motion: reduce) {
	.guest-beam,
	.guest-drop {
		animation-duration: 1ms;
	}
}
</style>
