<template>
	<!-- The far level (#2433): one tile per space with its name, owners and how many people are in it. -->
	<div class="pointer-events-none absolute inset-0" data-testid="far-layer">
		<div
			v-for="space in spaces"
			:key="space.name"
			class="far-tile absolute flex flex-col items-center justify-center overflow-hidden rounded-md text-center"
			:style="{
				left: `${space.x * tile + 1}px`,
				top: `${space.y * tile + 1}px`,
				width: `${space.width * tile - 2}px`,
				height: `${space.height * tile - 2}px`,
			}"
			:title="space.owners.length ? `${space.space_name} · ${space.owners.join(', ')}` : space.space_name"
			data-testid="far-tile"
		>
			<span class="truncate rounded bg-surface-white/70 px-1 text-xs font-medium text-ink-gray-9">{{ space.space_name }}</span>
			<span v-if="space.owners.length && space.height * tile > 40" class="truncate px-1 text-2xs text-ink-gray-6">
				{{ space.owners.join(", ") }}
			</span>
			<span v-if="space.people != null && space.height * tile > 24" class="text-2xs text-ink-gray-7" data-testid="far-people">
				{{ space.people === 1 ? __("1 person") : __("{0} people", [space.people]) }}
			</span>
		</div>
	</div>
</template>

<script setup>
import { __ } from "@spa/utils/i18n.js"

defineProps({
	spaces: { type: Array, default: () => [] },
	tile: { type: Number, default: 0 },
})
</script>

<style scoped>
.far-tile {
	/* See-through: a space's own background image stays visible. */
	background: color-mix(in srgb, var(--surface-white, #fff) 45%, transparent);
	border: 1px solid var(--outline-gray-3, #ccc);
}
</style>
