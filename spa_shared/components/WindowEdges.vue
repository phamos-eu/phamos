<template>
	<!-- The edges and corners one drags to resize a floating window (the chats with one person, the
	     chats on the Ophice map). The window works out its new box with `resizedBox` (utils/windowBox.js). -->
	<div
		v-for="edge in EDGES"
		:key="edge"
		:class="['window-edge', `window-edge--${edge}`]"
		:data-testid="`window-edge-${edge}`"
		@pointerdown.prevent="emit('start', $event, edge)"
	/>
</template>

<script setup>
import { EDGES } from "@spa/utils/windowBox.js"

const emit = defineEmits(["start"])
</script>

<style scoped>
/* A little over the border on both sides, so one also gets hold of it exactly on the edge. */
.window-edge {
	position: absolute;
	z-index: 10;
	touch-action: none;
}
.window-edge--n,
.window-edge--s {
	left: 8px;
	right: 8px;
	height: 9px;
	cursor: ns-resize;
}
.window-edge--e,
.window-edge--w {
	top: 8px;
	bottom: 8px;
	width: 9px;
	cursor: ew-resize;
}
.window-edge--n { top: -4px; }
.window-edge--s { bottom: -4px; }
.window-edge--e { right: -4px; }
.window-edge--w { left: -4px; }
.window-edge--ne,
.window-edge--nw,
.window-edge--se,
.window-edge--sw {
	width: 16px;
	height: 16px;
}
.window-edge--ne { top: -4px; right: -4px; cursor: nesw-resize; }
.window-edge--sw { bottom: -4px; left: -4px; cursor: nesw-resize; }
.window-edge--nw { top: -4px; left: -4px; cursor: nwse-resize; }
.window-edge--se { bottom: -4px; right: -4px; cursor: nwse-resize; }
</style>
