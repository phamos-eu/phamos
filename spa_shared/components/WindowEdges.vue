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
.window-edge {
	position: absolute;
	z-index: 10;
	touch-action: none;
}
.window-edge--n,
.window-edge--s {
	left: 8px;
	right: 8px;
	height: 6px;
	cursor: ns-resize;
}
.window-edge--e,
.window-edge--w {
	top: 8px;
	bottom: 8px;
	width: 6px;
	cursor: ew-resize;
}
.window-edge--n { top: 0; }
.window-edge--s { bottom: 0; }
.window-edge--e { right: 0; }
.window-edge--w { left: 0; }
.window-edge--ne,
.window-edge--nw,
.window-edge--se,
.window-edge--sw {
	width: 12px;
	height: 12px;
}
.window-edge--ne { top: 0; right: 0; cursor: nesw-resize; }
.window-edge--sw { bottom: 0; left: 0; cursor: nesw-resize; }
.window-edge--nw { top: 0; left: 0; cursor: nwse-resize; }
.window-edge--se { bottom: 0; right: 0; cursor: nwse-resize; }
</style>
