<template>
	<!--
		Spaces (#2436): land with owners, under the areas. Each shows a dashed frame and a name tag
		with its owners ("No owner" when none are left). "phamos office" covers the old map, so the
		Office space only shows while spaces are edited: the map looks as before.
		While editing spaces (map editors): drag on free land to draw a space, click a space to edit it.
		Owners (#2437) drag their own spaces to other free land; map editors any space. A click on
		your own space asks for more room (#2438). A claimed
		space's suggested spot shows as `preview` before it is confirmed.
		The name of a space in `named` is a button that shows its calendar (#2482). Only the name: the
		ground stays free for walking, and a press on the name still drags the map (data-pans).
	-->
	<div class="pointer-events-none absolute inset-0" data-testid="space-layer">
		<div
			v-for="space in shown"
			:key="space.name"
			class="space absolute rounded-lg"
			:class="{ 'space--editing': editing, 'space--orphan': space.no_owner }"
			:style="rectStyle(space)"
			data-testid="ophice-space"
		>
			<button
				v-if="isButton(space)"
				type="button"
				class="space__tag"
				:title="`${__('Show the calendar of {0}', [named[space.name].full_name])}\n${ownerText(space)}`"
				:aria-label="__('Show the calendar of {0}', [named[space.name].full_name])"
				:aria-pressed="named[space.name].user === shownCalendar"
				data-pans
				data-testid="space-name"
				@click="emit('name', named[space.name], $event.currentTarget)"
			>
				<span class="space__name">{{ space.space_name }}</span>
				<span class="space__owners">{{ ownerText(space) }}</span>
			</button>
			<span v-else class="space__tag" :title="ownerText(space)">
				<span class="space__name">{{ space.space_name }}</span>
				<span class="space__owners">{{ ownerText(space) }}</span>
			</span>
		</div>
		<div v-if="draft" class="space space--draft absolute rounded-lg" :style="rectStyle(draft)" />
		<div v-if="preview" class="space space--draft space--preview absolute rounded-lg" :style="rectStyle(preview)" data-testid="space-preview">
			<span class="space__tag"><span class="space__name">{{ __("Your space") }}</span></span>
		</div>
		<div
			v-if="editing"
			ref="layer"
			class="pointer-events-auto absolute inset-0"
			:style="{ cursor: start?.space ? 'grabbing' : 'crosshair' }"
			data-testid="space-draw-layer"
			@pointerdown="onDown"
			@pointermove="onMove"
			@pointerup="onUp"
			@pointercancel="cancel"
		/>
	</div>
</template>

<script setup>
import { computed, ref } from "vue"
import { __ } from "@spa/utils/i18n.js"
import { spaceAt, tileRect } from "../utils/ophiceSpaces.js"

const props = defineProps({
	spaces: { type: Array, default: () => [] },
	tile: { type: Number, required: true },
	cols: { type: Number, required: true },
	rows: { type: Number, required: true },
	editing: { type: Boolean, default: false },
	/** Map editors: draw new spaces and open a space's dialog */
	canDraw: { type: Boolean, default: false },
	/** Names of the spaces I may move */
	movable: { type: Array, default: () => [] },
	/** The calendars that the names of spaces open, by space: { "<space>": { user, full_name } } */
	named: { type: Object, default: () => ({}) },
	/** `user` of the one that is open */
	shownCalendar: { type: String, default: "" },
	/** A suggested spot to show (claiming my space), or null */
	preview: { type: Object, default: null },
})
const emit = defineEmits(["draw", "pick", "move", "ask", "name"])

const shown = computed(() => props.spaces.filter((s) => props.editing || s.space_type !== "Office"))

const isButton = (space) => !props.editing && Boolean(props.named[space.name])

const TYPE_LABELS = {
	Personal: __("Personal"),
	Team: __("Team"),
	Department: __("Department"),
	Implementation: __("Implementation"),
	Office: __("Office"),
}

function ownerText(space) {
	if (space.no_owner) return __("No owner")
	const names = [...new Set((space.owners || []).map((o) => o.full_name || o.user))]
	return `${TYPE_LABELS[space.space_type] || space.space_type} · ${names.join(", ")}`
}

function rectStyle(rect) {
	const t = props.tile
	return { left: `${rect.x * t}px`, top: `${rect.y * t}px`, width: `${rect.width * t}px`, height: `${rect.height * t}px` }
}

const layer = ref(null)
const start = ref(null)
const draft = ref(null)

function tileOf(event) {
	const box = layer.value.getBoundingClientRect()
	return [(event.clientX - box.left) / props.tile, (event.clientY - box.top) / props.tile]
}

function onDown(event) {
	if (event.button !== 0) return
	event.currentTarget.setPointerCapture?.(event.pointerId)
	const point = tileOf(event)
	const hit = spaceAt(props.spaces, point[0], point[1])
	// A press on a space I may move moves it; elsewhere a map editor draws.
	const space = hit && props.movable.includes(hit.name) ? hit : null
	start.value = { point, clientX: event.clientX, clientY: event.clientY, space, hit }
}

function onMove(event) {
	if (!start.value) return
	if (!draft.value && Math.hypot(event.clientX - start.value.clientX, event.clientY - start.value.clientY) < 4) return
	const g = start.value
	if (g.space) {
		const [px, py] = tileOf(event)
		const dx = Math.round(px - g.point[0])
		const dy = Math.round(py - g.point[1])
		const x = Math.max(0, Math.min(props.cols - g.space.width, g.space.x + dx))
		const y = Math.max(0, Math.min(props.rows - g.space.height, g.space.y + dy))
		draft.value = { x, y, width: g.space.width, height: g.space.height }
		return
	}
	if (props.canDraw && !g.hit) draft.value = tileRect(g.point, tileOf(event), props.cols, props.rows)
}

function onUp(event) {
	const began = start.value
	const rect = draft.value
	cancel()
	if (!began) return
	if (rect && began.space) {
		if (rect.x !== began.space.x || rect.y !== began.space.y) emit("move", began.space, { x: rect.x, y: rect.y })
		return
	}
	if (rect) return emit("draw", rect)
	// A click on my own space, without the map editor role: ask for more room (#2438).
	if (!props.canDraw) return began.space && emit("ask", began.space)
	// A click: edit the space there (spaces never overlap), or place a new one.
	const [x, y] = began.point
	if (began.hit) return emit("pick", began.hit)
	emit("draw", { x: Math.floor(x), y: Math.floor(y), width: 0, height: 0 })
}

function cancel() {
	start.value = null
	draft.value = null
}
</script>

<style scoped>
.space {
	border: 2px dashed rgba(71, 85, 105, 0.55);
	background: rgba(148, 163, 184, 0.06);
}
.space--editing {
	border-color: rgba(37, 99, 235, 0.7);
	background: rgba(37, 99, 235, 0.05);
}
.space--orphan {
	border-color: rgba(217, 119, 6, 0.75);
}
.space--preview {
	animation: space-preview 1.2s ease-in-out infinite alternate;
}
@keyframes space-preview {
	from {
		background: rgba(37, 99, 235, 0.08);
	}
	to {
		background: rgba(37, 99, 235, 0.22);
	}
}
.space--draft {
	border: 2px solid rgba(37, 99, 235, 0.9);
	background: rgba(37, 99, 235, 0.12);
}
.space__tag {
	position: absolute;
	left: 4px;
	top: 4px;
	display: flex;
	max-width: calc(100% - 8px);
	align-items: baseline;
	gap: 6px;
	overflow: hidden;
	white-space: nowrap;
	border-radius: 9999px;
	background: rgba(15, 23, 42, 0.7);
	padding: 1px 8px;
	font-size: 11px;
	line-height: 16px;
	color: white;
}
button.space__tag {
	pointer-events: auto;
	cursor: pointer;
}
button.space__tag:hover,
button.space__tag:focus-visible {
	background: rgba(15, 23, 42, 0.9);
}
button.space__tag:focus-visible {
	outline: 2px solid white;
	outline-offset: -3px;
}
.space__name {
	font-weight: 600;
}
.space__owners {
	overflow: hidden;
	text-overflow: ellipsis;
	opacity: 0.8;
}
</style>
