<template>
	<!--
		Fog of war (#2090) over the ground I have not been to. A small canvas, stretched over the map:
		it is drawn again only when I clear a block, so panning and walking cost nothing. It covers the
		background image too where that reaches beyond the grid. No clicks: the map below takes them.
	-->
	<canvas ref="canvas" class="pointer-events-none absolute max-w-none" :style="style" aria-hidden="true" data-testid="map-fog" />
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { BLOCK, blockAt } from "../utils/fog.js"

const props = defineProps({
	/** One byte per block, 1 = clear (utils/fog.js) */
	cleared: { type: Uint8Array, required: true },
	/** What to cover, in grid tiles: { x, y, w, h } (the grid and the image together) */
	canvas: { type: Object, required: true },
	/** The walkable grid; ground beyond it is as clear as the nearest block inside. */
	cols: { type: Number, required: true },
	rows: { type: Number, required: true },
	tile: { type: Number, required: true },
})

// Px of the canvas per block: enough for soft edges when it is stretched.
const DOT = 8
const FADE_MS = 450
// Dark blue-grey, a little lighter and darker from block to block, so it looks like clouds.
const COLOR = [38, 48, 68]
const CLOUD = 16

const canvas = ref(null)

/** The blocks the canvas covers: { col, row, cols, rows }. */
const span = computed(() => {
	const col = Math.floor(props.canvas.x / BLOCK)
	const row = Math.floor(props.canvas.y / BLOCK)
	return {
		col,
		row,
		cols: Math.max(1, Math.ceil((props.canvas.x + props.canvas.w) / BLOCK) - col),
		rows: Math.max(1, Math.ceil((props.canvas.y + props.canvas.h) / BLOCK) - row),
	}
})
const style = computed(() => {
	const px = (tiles) => `${tiles * props.tile}px`
	const s = span.value
	// Whole blocks may reach a tile past the map: cut off there.
	const right = Math.max(0, (s.col + s.cols) * BLOCK - props.canvas.x - props.canvas.w)
	const bottom = Math.max(0, (s.row + s.rows) * BLOCK - props.canvas.y - props.canvas.h)
	const left = props.canvas.x - s.col * BLOCK
	const top = props.canvas.y - s.row * BLOCK
	return {
		left: px(s.col * BLOCK),
		top: px(s.row * BLOCK),
		width: px(s.cols * BLOCK),
		height: px(s.rows * BLOCK),
		clipPath: `inset(${px(top)} ${px(right)} ${px(bottom)} ${px(left)})`,
	}
})

/** The same cloud on every visit: a number from 0 to 1 per block. */
function cloud(col, row) {
	const n = Math.sin(col * 127.1 + row * 311.7) * 43758.5453
	return n - Math.floor(n)
}

// How thick the fog is per block now (0 to 1); it moves to where it should be when it changes.
let thick = null
let small = null
let frame = 0
let last = 0

function target(s, i) {
	const x = (s.col + (i % s.cols) + 0.5) * BLOCK
	const y = (s.row + Math.floor(i / s.cols) + 0.5) * BLOCK
	const block = blockAt(Math.max(0, Math.min(props.cols - 0.5, x)), Math.max(0, Math.min(props.rows - 0.5, y)))
	return props.cleared[block] ? 0 : 1
}

function paint(now = performance.now()) {
	frame = 0
	const el = canvas.value
	if (!el) return
	const s = span.value
	const count = s.cols * s.rows
	const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches
	// First time, or another map size: no fading.
	const jump = still || thick?.length !== count || small.width !== s.cols
	if (jump) {
		thick = new Float32Array(count)
		small = document.createElement("canvas")
		small.width = s.cols
		small.height = s.rows
		el.width = s.cols * DOT
		el.height = s.rows * DOT
	}
	const step = Math.min(1, (last ? now - last : 16) / FADE_MS)
	let moving = false
	const image = new ImageData(s.cols, s.rows)
	for (let i = 0; i < count; i++) {
		const to = target(s, i)
		if (jump) thick[i] = to
		else if (thick[i] !== to) {
			thick[i] = to > thick[i] ? Math.min(to, thick[i] + step) : Math.max(to, thick[i] - step)
			moving = moving || thick[i] !== to
		}
		const shade = (cloud(s.col + (i % s.cols), s.row + Math.floor(i / s.cols)) - 0.5) * 2 * CLOUD
		image.data[i * 4] = COLOR[0] + shade
		image.data[i * 4 + 1] = COLOR[1] + shade
		image.data[i * 4 + 2] = COLOR[2] + shade
		image.data[i * 4 + 3] = thick[i] * 255
	}
	small.getContext("2d").putImageData(image, 0, 0)
	const context = el.getContext("2d")
	context.clearRect(0, 0, el.width, el.height)
	context.imageSmoothingEnabled = true
	context.imageSmoothingQuality = "high"
	context.drawImage(small, 0, 0, el.width, el.height)
	last = moving ? now : 0
	if (moving) frame = requestAnimationFrame(paint)
}

function schedule() {
	if (!frame) frame = requestAnimationFrame(paint)
}
onMounted(() => paint())
watch(() => [props.cleared, span.value, props.cols, props.rows], schedule)
onBeforeUnmount(() => cancelAnimationFrame(frame))
</script>
