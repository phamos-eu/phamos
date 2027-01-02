<template>
	<FollowupPage v-if="boot.followup" :link="boot.followup" />
	<div v-else class="min-h-screen bg-surface-gray-1 text-ink-gray-9">
		<div v-if="error" class="mx-auto max-w-3xl px-4 py-10 text-base" role="alert">
			<p class="text-ink-gray-9">{{ error }}</p>
			<Button class="mt-4" size="md" @click="load">{{ __("Try again") }}</Button>
		</div>
		<p v-else-if="!catalog" class="mx-auto max-w-3xl px-4 py-10 text-base text-ink-gray-5">{{ __("Loading…") }}</p>
		<ConfiguratorFlow
			v-else
			:catalog="catalog"
			:can-send="Boolean(boot.can_send)"
			:can-describe="Boolean(boot.can_describe)"
			:lang="lang"
			:other-language="otherLanguage"
			:home-url="lang === 'en' ? '/en' : '/'"
			:log-steps="Boolean(boot.step_log)"
			:start-module="moduleToAdd"
		>
			<template #send-to-phamos="{ answers, sent }">
				<SendToPhamos :answers="normalizeAnswers(answers)" :language="lang" @sent="sent" />
			</template>
		</ConfiguratorFlow>
	</div>
</template>

<script setup>
import ConfiguratorFlow from "@spa/configurator/ConfiguratorFlow.vue"
import SendToPhamos from "@spa/configurator/SendToPhamos.vue"
import { normalizeAnswers } from "@spa/configurator/model.js"
import { __ } from "@spa/utils/i18n.js"
import Button from "frappe-ui/src/components/Button/Button.vue"
import { computed, onMounted, ref } from "vue"
import FollowupPage from "./views/FollowupPage.vue"

const boot = window.frappe?.boot || {}
const lang = boot.lang || "de"
const catalog = ref(null)
const error = ref("")

// "Add to my configuration" on a module page (#2546): ?module=<Implementation Module>. Taken out of the address
// at once, so a reload does not add a module again that the visitor has removed since.
const moduleToAdd = takeModule()

function takeModule() {
	const url = new URL(window.location.href)
	const name = url.searchParams.get("module") || ""
	if (!name) return ""
	url.searchParams.delete("module")
	window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash)
	return name
}

const otherLanguage = computed(() => {
	const other = lang === "de" ? "en" : "de"
	const url = boot.routes?.[other]
	return url ? { lang: other, url, label: other === "de" ? "Deutsch" : "English" } : null
})

async function load() {
	error.value = ""
	try {
		// A GET without a CSRF token: guests only read here, nothing is sent.
		const response = await fetch(
			`/api/method/phamos.configurator.web.get_catalog?lang=${encodeURIComponent(lang)}`,
			{ headers: { Accept: "application/json" }, credentials: "same-origin" }
		)
		if (!response.ok) throw new Error(String(response.status))
		catalog.value = (await response.json()).message
	} catch (e) {
		error.value =
			e.message === "429"
				? __("Too many requests. Please wait a moment and try again.")
				: __("The configurator could not be loaded. Please try again.")
	}
}

// A follow-up link (#1787) shows its questions instead of the configurator.
onMounted(() => {
	if (!boot.followup) load()
})
</script>
