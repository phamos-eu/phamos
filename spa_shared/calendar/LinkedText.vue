<template>
	<!-- Plain text whose web addresses can be clicked, e.g. the link to a video call. -->
	<template v-for="(part, index) in splitLinks(text)" :key="index">
		<a v-if="part.href" :href="part.href" target="_blank" rel="noopener noreferrer" class="break-all text-ink-blue-3 underline">{{ part.text }}</a>
		<template v-else>{{ part.text }}</template>
	</template>
</template>

<script setup>
import { splitLinks } from "./text.js"

defineProps({ text: { type: String, default: "" } })
</script>
