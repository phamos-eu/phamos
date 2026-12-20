<template>
	<!--
		Board spaces (spike): the records of a doctype (Issues) as piles of paper on the map, one pile
		per status, side by side like kanban columns. The higher the pile, the more records. Click a
		pile for its newest records; each opens in the Desk in a new tab.
	-->
	<div v-if="!editing" class="pointer-events-none absolute inset-0" data-testid="board-layer">
		<div v-for="area in boards" :key="area.name" class="absolute" :style="boxStyle(area)">
			<div class="board__row">
				<div v-for="pile in piles(area)" :key="pile.status" class="board__column">
					<button
						type="button"
						class="board__pile pointer-events-auto"
						:class="{ 'board__pile--empty': !pile.count }"
						:style="pileStyle(area, pile)"
						:title="__('{0}: {1}', [__(pile.status), pile.count])"
						data-no-pan
						data-testid="board-pile"
						@pointerdown.stop
						@click.stop="toggle(area, pile)"
					>
						<span
							v-for="i in sheets(pile)"
							:key="i"
							class="board__sheet"
							:style="sheetStyle(i)"
						/>
						<span class="board__count">{{ pile.count }}</span>
					</button>
					<span class="board__label truncate">{{ __(pile.status) }}</span>

					<div
						v-if="open && open.area === area.name && open.status === pile.status"
						class="board__menu pointer-events-auto"
						data-no-pan
						data-testid="board-menu"
						@pointerdown.stop
						@click.stop
						@wheel.stop
					>
						<div class="px-2 pb-1 text-xs font-medium text-ink-gray-5">
							{{ __(pile.status) }} · {{ pile.count }}
						</div>
						<a
							v-for="item in pile.items"
							:key="item.name"
							:href="`/app/${data[area.name].route}/${encodeURIComponent(item.name)}`"
							target="_blank"
							rel="noopener"
							class="block truncate rounded-md px-2 py-1 text-sm text-ink-gray-8 hover:bg-surface-gray-2"
						>
							<span class="text-ink-gray-5">{{ item.name }}</span> {{ item.title }}
						</a>
						<a
							v-if="pile.count > pile.items.length"
							:href="`/app/${data[area.name].route}?status=${encodeURIComponent(pile.status)}`"
							target="_blank"
							rel="noopener"
							class="block rounded-md px-2 py-1 text-xs text-ink-gray-6 hover:bg-surface-gray-2"
						>
							{{ __("All {0} in the Desk", [pile.count]) }}
						</a>
					</div>
				</div>
			</div>
		</div>
	</div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue"
import { call } from "frappe-ui"

const props = defineProps({
	areas: { type: Array, default: () => [] },
	tile: { type: Number, default: 0 },
	editing: { type: Boolean, default: false },
})

const API = "phamos.api.ophice_board"
// Re-read every half minute: a spike, no realtime yet.
const REFRESH_MS = 30000
// The pile stops growing at this many sheets; the number says the rest.
const MAX_SHEETS = 16
const HUES = { Open: 215, Replied: 30, "On Hold": 0, Resolved: 175, Closed: 0, Merged: 0 }
const GREY = new Set(["On Hold", "Closed", "Merged"])

const boards = computed(() => props.areas.filter((a) => a.kind === "Board"))
const data = reactive({})
const open = ref(null)

async function load() {
	for (const area of boards.value) {
		try {
			data[area.name] = await call(`${API}.get_board`, { area: area.name })
		} catch {
			// A board that fails stays empty; the others still load.
		}
	}
}

function piles(area) {
	return data[area.name]?.piles || []
}

function boxStyle(area) {
	const t = props.tile
	return {
		left: `${area.x * t}px`,
		top: `${area.y * t}px`,
		width: `${area.width * t}px`,
		height: `${area.height * t}px`,
	}
}

function sheets(pile) {
	return Math.min(pile.count, MAX_SHEETS)
}

function pileStyle(area, pile) {
	const n = Math.max(piles(area).length, 1)
	const column = (area.width * props.tile) / n
	const width = Math.max(18, Math.min(column * 0.8, props.tile * 2))
	return {
		"--sheet-w": `${width}px`,
		"--sheet-h": `${width * 0.72}px`,
		"--step": `${Math.max(2, width / 16)}px`,
		"--top": Math.max(sheets(pile) - 1, 0),
		"--hue": HUES[pile.status] ?? 265,
		"--sat": GREY.has(pile.status) ? "8%" : "70%",
	}
}

// Each sheet a little higher and a little askew, so the pile looks stacked by hand.
function sheetStyle(i) {
	const tilt = ((i * 37) % 7) - 3
	const shift = ((i * 53) % 5) - 2
	return { transform: `translate(${shift}px, calc(var(--step) * -${i - 1})) rotate(${tilt}deg)` }
}

function toggle(area, pile) {
	const same = open.value && open.value.area === area.name && open.value.status === pile.status
	open.value = same || !pile.count ? null : { area: area.name, status: pile.status }
}

function close() {
	open.value = null
}

let timer = null
onMounted(() => {
	load()
	timer = setInterval(load, REFRESH_MS)
	window.addEventListener("click", close)
})
onBeforeUnmount(() => {
	clearInterval(timer)
	window.removeEventListener("click", close)
})
// A board drawn or removed while the page is open.
watch(() => boards.value.map((a) => a.name).join(), load)
</script>

<style scoped>
.board__row {
	display: flex;
	height: 100%;
	align-items: flex-end;
	padding: 26px 2% 4px;
}
.board__column {
	position: relative;
	display: flex;
	flex: 1 1 0;
	min-width: 0;
	flex-direction: column;
	align-items: center;
	gap: 4px;
}
.board__pile {
	position: relative;
	width: var(--sheet-w);
	height: calc(var(--sheet-h) + var(--step) * 15);
	cursor: pointer;
	border-radius: 6px;
}
.board__pile--empty {
	cursor: default;
}
.board__pile--empty::after {
	content: "";
	position: absolute;
	left: 0;
	right: 0;
	bottom: 0;
	height: var(--sheet-h);
	border: 1.5px dashed var(--outline-gray-3, #c7c7c7);
	border-radius: 4px;
}
.board__sheet {
	position: absolute;
	left: 0;
	bottom: 0;
	width: var(--sheet-w);
	height: var(--sheet-h);
	border-radius: 3px;
	background: hsl(var(--hue) var(--sat) 96%);
	border: 1px solid hsl(var(--hue) var(--sat) 62%);
	box-shadow: 0 1px 2px rgb(0 0 0 / 0.12);
	transition: transform 0.2s ease;
}
.board__pile:hover .board__sheet {
	border-color: hsl(var(--hue) var(--sat) 45%);
}
.board__count {
	position: absolute;
	left: 50%;
	bottom: calc(var(--sheet-h) / 2 + var(--step) * var(--top));
	transform: translate(-50%, 50%);
	font-size: max(11px, calc(var(--sheet-w) / 4));
	font-weight: 600;
	color: hsl(var(--hue) var(--sat) 30%);
	pointer-events: none;
}
.board__pile--empty .board__count {
	color: var(--ink-gray-4, #999);
}
.board__label {
	max-width: 100%;
	font-size: 11px;
	font-weight: 500;
	color: var(--ink-gray-7, #444);
	text-shadow: 0 0 3px rgb(255 255 255 / 0.9);
}
.board__menu {
	position: absolute;
	top: calc(100% + 6px);
	left: 50%;
	z-index: 30;
	width: 18rem;
	max-height: 20rem;
	overflow-y: auto;
	transform: translateX(-50%);
	border-radius: 0.75rem;
	border: 1px solid var(--outline-gray-2, #e2e2e2);
	background: var(--surface-white, #fff);
	padding: 0.5rem;
	box-shadow: 0 10px 25px rgb(0 0 0 / 0.15);
}
@media (prefers-reduced-motion: reduce) {
	.board__sheet {
		transition: none;
	}
}
</style>
