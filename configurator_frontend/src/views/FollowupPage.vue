<template>
	<!-- Follow-up questions (#1787), opened from the link in a follow-up mail: ?followup=<row>&token=…[&action=…].
	     No login; the token is the permission. Pause and opt-out links ask once with a button (mail scanners
	     open links, they don't press buttons). -->
	<div class="min-h-screen bg-surface-gray-1 text-ink-gray-9">
		<main class="mx-auto flex max-w-3xl flex-col gap-5 px-4 pb-16 pt-8">
			<p v-if="loading" class="text-base text-ink-gray-5">{{ __("Loading…") }}</p>

			<!-- The opt-out of an older mail works even when its questions are closed: only the error stays hidden. -->
			<div v-else-if="error && !(action === 'opt_out' && !actionDone)" class="flex flex-col gap-3" role="alert">
				<p class="text-base text-ink-gray-9">{{ error }}</p>
				<Button v-if="canRetry" size="md" class="self-start" @click="load">{{ __("Try again") }}</Button>
			</div>

			<!-- pause / opt-out from the mail's links -->
			<section v-else-if="action && !actionDone" class="flex flex-col gap-3 rounded-lg border border-outline-gray-2 bg-surface-white p-4">
				<h1 class="text-xl font-semibold">
					{{ action === "opt_out" ? __("Stop all follow-up questions?") : __("Pause these questions?") }}
				</h1>
				<p class="text-base text-ink-gray-7">
					{{
						action === "opt_out"
							? __("We will send you no more follow-up questions. Your configuration and your quotation request stay as they are.")
							: __("We will ask you again later. You can also come back with this link at any time.")
					}}
				</p>
				<div class="flex flex-wrap gap-2">
					<Button variant="solid" size="md" :loading="busy" @click="runAction">
						{{ action === "opt_out" ? __("Yes, stop them") : __("Yes, pause") }}
					</Button>
					<Button size="md" variant="subtle" @click="action = null">{{ __("Show the questions instead") }}</Button>
				</div>
			</section>

			<p v-else-if="actionDone" class="rounded-lg border border-outline-gray-2 bg-surface-white p-4 text-base" role="status">
				{{ actionDone }}
			</p>

			<template v-else-if="page">
				<header class="flex flex-col gap-1">
					<p v-if="progress" class="text-sm text-ink-gray-5">{{ progress }}</p>
					<h1 ref="heading" tabindex="-1" class="text-2xl font-semibold outline-none">{{ page.set.title }}</h1>
					<p v-if="page.set.intro && !finish" class="text-base text-ink-gray-7">{{ page.set.intro }}</p>
					<p v-if="!finish" class="text-sm text-ink-gray-5">{{ aboutMinutes(page.set.minutes, __) }}</p>
				</header>

				<!-- the Finish screen -->
				<section v-if="finish" class="flex flex-col gap-4">
					<p class="text-base text-ink-gray-8" role="status">{{ __("Thank you, your answers are saved.") }}</p>

					<div v-if="finish.next_part" class="flex flex-wrap gap-2">
						<Button variant="solid" size="md" :loading="busy" @click="continuePart">
							{{ finish.next_title ? __("Continue with {0} now", [finish.next_title]) : __("Continue with part {0} now", [finish.next_part]) }}
						</Button>
						<Button size="md" variant="ghost" @click="later">{{ __("Later") }}</Button>
					</div>

					<template v-else-if="finish.sets && finish.sets.length">
						<h2 class="text-lg font-semibold">{{ __("What comes next") }}</h2>
						<ul class="grid gap-3 sm:grid-cols-2">
							<li
								v-for="(set, index) in orderedSets"
								:key="set.key"
								class="flex flex-col gap-2 rounded-lg border border-outline-gray-2 bg-surface-white p-4"
							>
								<span v-if="index === 0" class="text-sm text-ink-gray-5">{{ __("Next") }}</span>
								<span class="text-base font-medium">{{ set.title }}</span>
								<span class="text-sm text-ink-gray-6">{{ set.summary }}</span>
								<span class="text-sm text-ink-gray-5">{{ aboutMinutes(set.minutes, __) }}</span>
								<div class="mt-auto flex flex-wrap gap-2 pt-1">
									<Button :variant="index === 0 ? 'solid' : 'subtle'" size="sm" :loading="busy" @click="choose(set.key, true)">
										{{ __("Continue now") }}
									</Button>
									<Button size="sm" variant="ghost" @click="choose(set.key, false)">{{ __("Later") }}</Button>
								</div>
							</li>
						</ul>
					</template>

					<p v-else class="text-base text-ink-gray-8">{{ __("That was all. We will get back to you soon.") }}</p>
					<p v-if="notice" class="text-base text-ink-gray-7" role="status">{{ notice }}</p>
				</section>

				<!-- the questions -->
				<form v-else class="flex flex-col gap-6" novalidate @submit.prevent="save(true)">
					<QuestionSetStep :sections="page.sections" :values="values" @update="setValue" />
					<p v-if="formError" class="text-base text-ink-red-4" role="alert">{{ formError }}</p>
					<div class="flex flex-wrap items-center gap-2">
						<Button type="submit" variant="solid" size="md" :loading="busy">{{ __("Finish") }}</Button>
						<Button type="button" size="md" variant="ghost" :loading="busy" @click="save(false)">{{ __("Save and continue later") }}</Button>
						<span v-if="notice" class="text-sm text-ink-gray-6" role="status">{{ notice }}</span>
					</div>
				</form>

				<footer v-if="!finish" class="flex flex-wrap gap-4 border-t border-outline-gray-2 pt-4 text-sm">
					<button type="button" class="text-ink-gray-6 underline" @click="action = 'pause'">{{ __("Pause these questions") }}</button>
					<button type="button" class="text-ink-gray-6 underline" @click="action = 'opt_out'">{{ __("No more follow-up questions") }}</button>
				</footer>
			</template>
		</main>
	</div>
</template>

<script setup>
import { messageOf, post } from "@spa/configurator/api.js"
import { aboutMinutes, firstSumMismatch, missingRequired, progressLabel, visibleAnswers } from "@spa/configurator/followupModel.js"
import QuestionSetStep from "@spa/configurator/QuestionSetStep.vue"
import { __ } from "@spa/utils/i18n.js"
import Button from "frappe-ui/src/components/Button/Button.vue"
import { computed, nextTick, onMounted, reactive, ref } from "vue"

const props = defineProps({
	/** {name, token, action} from the page boot (phamos/www/configurator.py). */
	link: { type: Object, required: true },
})

const METHOD = "phamos.configurator.web."
const page = ref(null)
const values = reactive({})
const finish = ref(null)
const loading = ref(true)
const busy = ref(false)
const error = ref("")
const canRetry = ref(false)
const formError = ref("")
const notice = ref("")
const action = ref(props.link.action || null)
const actionDone = ref("")
const heading = ref(null)

const progress = computed(() => (page.value ? progressLabel(page.value, __) : ""))
// After the kick-off, the set the prospect picked comes first.
const orderedSets = computed(() => {
	const sets = [...(finish.value?.sets || [])]
	const picked = page.value?.kickoff ? page.value.answers?.first_set || values.first_set : null
	return sets.sort((a, b) => (b.key === picked) - (a.key === picked))
})

function args(extra = {}) {
	return { name: props.link.name, token: props.link.token, ...extra }
}

async function load() {
	loading.value = true
	error.value = ""
	try {
		const data = await post(METHOD + "get_followup", args())
		page.value = data
		Object.assign(values, data.answers || {})
		finish.value = data.finish
	} catch (e) {
		canRetry.value = !["404", "403"].includes(e.message)
		error.value = canRetry.value ? __("The questions could not be loaded. Please try again.") : __("This link no longer works.")
	} finally {
		loading.value = false
		await nextTick()
		heading.value?.focus()
	}
}

function setValue(key, value) {
	values[key] = value
	formError.value = ""
}

/** Brings the question into view and puts the cursor where the answer is missing: an empty text, number or date
 * field (in a table: an empty required cell), else the question's first field or option. */
async function focusQuestion(question) {
	await nextTick()
	const key = question.item ? `${question.key}|${question.item}` : question.key
	const fieldset = document.querySelector(`[data-answer-key="${CSS.escape(key)}"]`)
	if (!fieldset) return
	const fields = [...fieldset.querySelectorAll("input, textarea, button")].filter((el) => !el.disabled)
	const typed = (el) => el.tagName === "TEXTAREA" || (el.tagName === "INPUT" && !["radio", "checkbox"].includes(el.type))
	const empty = fields.find((el) => typed(el) && !el.value && (question.type !== "table" || el.dataset.required !== undefined))
	const target = empty || fields[0]
	const smooth = !window.matchMedia("(prefers-reduced-motion: reduce)").matches
	fieldset.scrollIntoView({ block: "center", behavior: smooth ? "smooth" : "auto" })
	target?.focus({ preventScroll: true })
	if (!empty && target?.select && typed(target)) target.select()
}

async function save(done) {
	formError.value = ""
	notice.value = ""
	if (done) {
		const missing = missingRequired(page.value.sections, values)
		if (missing.length) {
			formError.value = __("Please answer: {0}", [missing[0].label])
			focusQuestion(missing[0])
			return
		}
		const mismatch = firstSumMismatch(page.value.sections, values)
		if (mismatch) {
			formError.value = mismatch.message
			focusQuestion(mismatch.question)
			return
		}
	}
	busy.value = true
	try {
		const result = await post(METHOD + "save_followup", args({ answers: visibleAnswers(page.value.sections, values), done: done ? 1 : 0 }))
		if (done) {
			finish.value = result.finish
			await nextTick()
			heading.value?.focus()
		} else {
			notice.value = __("Saved. You can come back with the same link.")
		}
	} catch (e) {
		formError.value = messageOf(e) || __("Saving did not work. Please try again.")
	} finally {
		busy.value = false
	}
}

async function choose(setKey, now) {
	busy.value = true
	notice.value = ""
	try {
		const result = await post(METHOD + "choose_next", args({ set_key: setKey, now: now ? 1 : 0 }))
		if (now && result.link) window.location.href = result.link
		else later()
	} catch (e) {
		notice.value = messageOf(e) || __("That did not work. Please try again.")
	} finally {
		busy.value = false
	}
}

async function continuePart() {
	busy.value = true
	try {
		const result = await post(METHOD + "continue_followup", args())
		window.location.href = result.link
	} catch (e) {
		notice.value = messageOf(e) || __("That did not work. Please try again.")
	} finally {
		busy.value = false
	}
}

function later() {
	notice.value = __("Fine. We will send you the next questions by e-mail in a few days.")
}

async function runAction() {
	busy.value = true
	try {
		if (action.value === "opt_out") {
			await post(METHOD + "opt_out", args())
			actionDone.value = __("Done. You will get no more follow-up questions from us.")
		} else {
			const result = await post(METHOD + "pause_followup", args())
			actionDone.value = __("Paused. We will ask you again on {0}.", [result.until])
		}
	} catch (e) {
		actionDone.value = messageOf(e) || __("That did not work. Please try again.")
	} finally {
		busy.value = false
	}
}

onMounted(load)
</script>
