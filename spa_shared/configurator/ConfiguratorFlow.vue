<template>
	<!-- The configurator's stages A–F and H (#2246). Answers live in the browser (storage + file);
	     "Send to phamos" (#2247) goes into the slot. In staff mode (#2248) the answers describe a record
	     and "Save" stores them in its one configuration (the visitor's, if they sent one); "Save revision" keeps
	     a snapshot of it (#2269). -->
	<div class="flex min-h-full flex-col bg-surface-gray-1">
		<StageHeader
			:stages="stages"
			:stage-index="stageIndex"
			:progress="progress"
			:can-go-back="index > 0"
			:other-language="otherLanguage"
			:home-url="homeUrl"
			@back="back"
		/>

		<main class="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-5 px-4 pb-32 pt-6">
			<!-- Staff mode: which record these answers describe -->
			<div
				v-if="record"
				class="flex flex-wrap items-baseline gap-x-3 gap-y-1 rounded border border-outline-gray-2 bg-surface-white px-3 py-2 text-sm"
				role="status"
			>
				<span class="text-ink-gray-9">{{ __("Describing {0}", [record.title]) }}</span>
				<span class="text-ink-gray-5">{{ __(record.doctype) }} {{ record.name }}</span>
				<span class="text-ink-gray-5">{{ recordStatus }}</span>
				<span v-if="saveError" class="text-ink-red-4" role="alert">{{ saveError }}</span>
				<button v-if="screen.type !== 'intro'" type="button" class="ml-auto text-ink-gray-6 underline" @click="goto('intro')">
					{{ __("Change") }}
				</button>
			</div>

			<!-- A: what this is -->
			<template v-if="screen.type === 'intro'">
				<h1 ref="heading" tabindex="-1" class="text-2xl font-semibold text-ink-gray-9 outline-none">
					{{ __("Configure your implementation") }}
				</h1>
				<div class="flex flex-col gap-3 text-base text-ink-gray-7">
					<p>{{ __("Choose the modules and apps you need, when you want to start and how you want to run it. It takes about 10 minutes.") }}</p>
					<p>{{ __("Your answers stay in this browser until you choose to send them to us, and you can download them at any time.") }}</p>
				</div>
				<p v-if="!record && chosenModules.length" class="rounded border border-outline-gray-2 bg-surface-white p-3 text-base text-ink-gray-8" role="status">
					{{ __("In your configuration: {0}", [chosenModules.map((m) => m.title).join(", ")]) }}
				</p>
				<div class="flex flex-wrap gap-2">
					<Button variant="solid" size="md" @click="next">{{ __("Start") }}</Button>
					<Button v-if="resumeScreen" size="md" @click="goto(resumeScreen)">{{ __("Pick up where you left off") }}</Button>
					<Button size="md" @click="fileInput?.click()">{{ __("Continue from a file") }}</Button>
					<input ref="fileInput" type="file" accept=".json,application/json" class="hidden" @change="onFile" />
				</div>
				<p v-if="fileError" class="text-base text-ink-red-4" role="alert">{{ fileError }}</p>
				<StaffPicker v-if="canDescribe" :record="record" @pick="pickRecord" />
				<p v-if="recordError" class="text-base text-ink-red-4" role="alert">{{ recordError }}</p>
				<!-- no keyboard on a phone: the hint only from the sm breakpoint -->
				<p class="hidden text-sm text-ink-gray-5 sm:block">{{ __("Keyboard: 1–9 choose, Enter continues, ← goes back, S skips, ? shows the step's introduction again.") }}</p>
			</template>

			<!-- H: summary -->
			<template v-else-if="screen.type === 'summary'">
				<h1 ref="heading" tabindex="-1" class="text-2xl font-semibold text-ink-gray-9 outline-none">{{ __("Your answers") }}</h1>
				<p v-if="notice" class="rounded border border-outline-gray-2 bg-surface-white p-3 text-base text-ink-gray-8" role="status">{{ notice }}</p>
				<SummaryView
					:answers="answers"
					:catalog="catalog"
					:screens="screens"
					:stages="stages"
					:lang="lang"
					:home-url="homeUrl"
					@edit="editStage"
					@goto="goto"
				/>
				<div class="flex flex-wrap gap-2">
					<Button v-if="record" variant="solid" size="md" :loading="saving" @click="save">{{ __("Save") }}</Button>
					<Button :variant="record ? 'subtle' : 'solid'" size="md" @click="download">{{ __("Download my answers") }}</Button>
					<Button size="md" variant="ghost" @click="startOver">{{ __("Start over") }}</Button>
				</div>
				<!-- Staff mode: keep this state as a revision of the configuration (#2269). -->
				<div v-if="record" class="flex flex-wrap items-end gap-2">
					<label class="flex min-w-[16rem] flex-1 flex-col gap-1 text-sm text-ink-gray-7">
						{{ __("Note for the revision (optional)") }}
						<input
							v-model="revisionNote"
							type="text"
							maxlength="500"
							class="rounded border border-outline-gray-2 bg-surface-white px-2 py-1.5 text-base text-ink-gray-9"
						/>
					</label>
					<Button size="md" :loading="savingRevision" @click="saveRevision">{{ __("Save revision") }}</Button>
					<span v-if="revisionMessage" class="w-full text-sm text-ink-gray-6" role="status">{{ revisionMessage }}</span>
				</div>
				<!-- "Send to phamos" (#2247), only where sending is possible. -->
				<section v-if="canSend && !record" class="mt-6 rounded-lg border border-outline-gray-2 bg-surface-white p-4">
					<h2 class="mb-3 text-lg font-semibold text-ink-gray-9">{{ __("Send to phamos") }}</h2>
					<slot name="send-to-phamos" :answers="answers" :sent="() => stepLog?.leave('Sent')" />
				</section>
			</template>

			<!-- B–F: the stage's introduction, until "Got it" -->
			<template v-else-if="showIntro">
				<h1 ref="heading" tabindex="-1" class="text-2xl font-semibold text-ink-gray-9 outline-none">{{ stage.title }}</h1>
				<div class="flex flex-col gap-3 text-base text-ink-gray-7">
					<p v-for="paragraph in stage.intro" :key="paragraph">{{ paragraph }}</p>
				</div>
				<div>
					<Button variant="solid" size="md" :title="__('Got it') + ' (Enter)'" @click="gotIt">{{ __("Got it") }}</Button>
				</div>
			</template>

			<!-- B–F: one question -->
			<template v-else>
				<h1 ref="heading" tabindex="-1" class="text-xl font-semibold text-ink-gray-9 outline-none">{{ screen.question }}</h1>
				<p v-if="screen.why" class="text-base text-ink-gray-6">
					{{ screen.why }}
					<button v-if="stage.intro" type="button" class="ml-1 text-sm text-ink-gray-5 underline" title="?" @click="reopenIntro">
						{{ __("About this step") }}
					</button>
				</p>

				<template v-if="screen.type === 'cards'">
					<section v-for="group in cardGroups" :key="group.label || 'modules'" class="flex flex-col gap-2">
						<h2 v-if="group.label" class="text-base font-semibold text-ink-gray-8">{{ group.label }}</h2>
						<!-- items-stretch: the cards of a row share one height, which choosing never changes (#2375) -->
						<ul class="grid items-stretch gap-3 sm:grid-cols-2">
							<ModuleCard
								v-for="entry in group.entries"
								:key="entry.module.name"
								:module="entry.module"
								:shortcut="entry.index < 9 ? entry.index + 1 : null"
								:chosen="isChosen(answers, entry.module.name)"
								:depth="depthOf(answers, entry.module.name)"
								:titles="titles"
								@toggle="toggle(entry.module.name)"
								@depth="(value) => chooseDepth(entry.module.name, value)"
							/>
						</ul>
					</section>
					<!-- Apps the catalog doesn't list, typed by the visitor (#2377). -->
					<section v-if="screen.other" class="flex flex-col gap-2">
						<h2 class="text-base font-semibold text-ink-gray-8">{{ screen.other.question }}</h2>
						<QuestionScreen ref="otherApps" :screen="screen.other" :value="valueOf(screen.other)" @update="updateOther" />
					</section>
					<!-- What the chosen modules usually need, in one place under the grid; never added by itself. -->
					<section v-if="screenHints.length" class="flex flex-col gap-2" aria-live="polite">
						<h2 class="text-base font-semibold text-ink-gray-8">{{ __("Often needed as well") }}</h2>
						<ul class="flex flex-col gap-2">
							<li
								v-for="hint in screenHints"
								:key="hint.for + hint.module"
								class="flex flex-wrap items-center gap-x-3 gap-y-1 rounded border border-outline-gray-2 bg-surface-white px-3 py-2 text-sm"
							>
								<span class="text-ink-gray-8">{{ __("{0} usually needs {1} ({2}).", [hint.forTitle, hint.title, hint.strength_label]) }}</span>
								<button
									v-if="hint.reason"
									type="button"
									class="text-ink-gray-6 underline"
									:aria-expanded="openReason === hint.for + hint.module"
									@click="openReason = openReason === hint.for + hint.module ? '' : hint.for + hint.module"
								>
									{{ __("Why?") }}
								</button>
								<div class="flex-1" />
								<Button size="sm" @click="addModule(answers, hint.module)">{{ __("Add {0}", [hint.title]) }}</Button>
								<p v-if="openReason === hint.for + hint.module" class="w-full text-ink-gray-6">{{ hint.reason }}</p>
							</li>
						</ul>
					</section>
				</template>
				<TimelineScreen
					v-else-if="screen.type === 'timeline'"
					:start="answers.start_date"
					:go-live="answers.go_live_target"
					:modules="chosenModules"
					:special-dates="answers.answers.special_dates"
					@range="setRange"
					:went-live="record?.doctype === 'Implementation' ? wentLiveRows : null"
					@module="moduleDate"
					@went-live="(name, date) => setModuleWentLive(answers, name, date)"
					@soon="startSoon"
					@unknown="skip(true)"
				/>
				<OperationTables v-else-if="screen.type === 'operation'" ref="question" :blocks="operationBlocks" :answers="answers" @choose="chooseOperation" />
				<form v-else @submit.prevent="next">
					<QuestionScreen
						ref="question"
						:screen="screen"
						:value="valueOf(screen)"
						:items="catalog[screen.source] || []"
						:modules="chosenModules"
						@update="update"
						@module-date="moduleDate"
					/>
				</form>
				<section v-if="screen.examples" class="flex flex-col gap-1">
					<h2 class="text-sm font-medium text-ink-gray-7">{{ __("Examples from other companies") }}</h2>
					<ul class="flex list-disc flex-col gap-1 pl-5 text-sm text-ink-gray-6">
						<li v-for="example in screen.examples" :key="example">{{ example }}</li>
					</ul>
				</section>
			</template>
		</main>

		<footer v-if="screen.key && !showIntro" class="fixed inset-x-0 bottom-0 border-t border-outline-gray-2 bg-surface-white">
			<div class="mx-auto flex max-w-3xl flex-wrap items-center gap-2 px-4 py-3">
				<Button size="md" variant="ghost" :title="__('Skip') + ' (S)'" @click="skip(false)">{{ __("Skip") }}</Button>
				<Button size="md" variant="ghost" @click="skip(true)">{{ __("I don't know") }}</Button>
				<div class="flex-1" />
				<Button v-if="stageEnd && record" size="md" :loading="saving" @click="save">{{ __("Save") }}</Button>
				<Button v-else-if="stageEnd" size="md" @click="download">{{ __("Download my answers") }}</Button>
				<Button variant="solid" size="md" :title="__('Continue') + ' (Enter)'" @click="next">{{ __("Continue") }}</Button>
			</div>
		</footer>
	</div>
</template>

<script setup>
// Single components, not the frappe-ui index: this runs on a public page and should load fast.
import Button from "frappe-ui/src/components/Button/Button.vue"
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue"
import { __ } from "../utils/i18n.js"
import OperationTables from "./OperationTables.vue"
import TimelineScreen from "./TimelineScreen.vue"
import { addDays, mondayOf, toIso } from "./weeks.js"
import ModuleCard from "./ModuleCard.vue"
import QuestionScreen from "./QuestionScreen.vue"
import StageHeader from "./StageHeader.vue"
import StaffPicker from "./StaffPicker.vue"
import SummaryView from "./SummaryView.vue"
import { get, messageOf, post } from "./api.js"
import { consumesKey, isTextField, shortcut } from "./keys.js"
import {
	addFromLink,
	addModule,
	buildFile,
	clearProgress,
	dependencyHints,
	emptyAnswers,
	groupedByKind,
	isChosen,
	kindOf,
	loadProgress,
	markAnswered,
	markSkipped,
	markUndecided,
	normalizeAnswers,
	readFile,
	saveProgress,
	setModuleGoLive,
	setModuleWentLive,
	depthOf,
	setDepth,
	toggleModule,
} from "./model.js"
import { buildScreens, buildStages, isStageEnd } from "./screens.js"
import { startStepLog } from "./stepLog.js"

const props = defineProps({
	// {modules, hosting, sla} from phamos.configurator.web.get_catalog
	catalog: { type: Object, required: true },
	// whether "Send to phamos" may show (#2247): guests enabled or logged in
	canSend: { type: Boolean, default: false },
	// staff mode (#2248): logged-in sales or implementation staff may describe a record
	canDescribe: { type: Boolean, default: false },
	lang: { type: String, default: "en" },
	// {lang, label, url} of the page in the other language
	otherLanguage: { type: Object, default: null },
	// the website's home page in the visitor's language; empty inside the cockpit
	homeUrl: { type: String, default: "" },
	// where progress is kept: the browser's localStorage when omitted, null keeps nothing
	storage: { type: Object, default: undefined },
	// whether the page reports the stages it leaves (#2543), without anything about the visitor
	logSteps: { type: Boolean, default: false },
	// a module to add to the answers before anything shows (#2546)
	startModule: { type: String, default: "" },
})

function browserStorage() {
	try {
		return window.localStorage
	} catch (e) {
		return null // blocked storage: the page still works, the file keeps the answers
	}
}

const storage = props.storage === undefined ? browserStorage() : props.storage

const apps = computed(() => (props.catalog.modules || []).filter((m) => m.kind !== "ERPNext module"))
const screens = computed(() =>
	buildScreens(__, { hosting: props.catalog.hosting || [], sla: props.catalog.sla || [], apps: apps.value })
)
const stages = computed(() => buildStages(__).filter((stage) => screens.value.some((s) => s.stage === stage.id)))
const titles = computed(() => Object.fromEntries((props.catalog.modules || []).map((m) => [m.name, m.title])))

const saved = loadProgress(storage)
const answers = reactive(saved?.answers || emptyAnswers())
const index = ref(0)
// "Add to my configuration" on a module page (#2546): added next to what this browser already has.
const added = addFromLink(answers, props.startModule, props.catalog.modules || [])
if (added) saveProgress(storage, answers, saved?.screen || "intro")
const resumeScreen = ref(saved?.screen && saved.screen !== "intro" ? saved.screen : "")

const screen = computed(() => screens.value[Math.min(index.value, screens.value.length - 1)])
const stageIndex = computed(() => Math.max(0, stages.value.findIndex((s) => s.id === screen.value.stage)))
const progress = computed(() => Math.round((index.value / Math.max(1, screens.value.length - 1)) * 100))
const stageEnd = computed(() => isStageEnd(screens.value, index.value))

const stage = computed(() => stages.value[stageIndex.value] || {})

const stepLog = props.logSteps ? startStepLog({ language: props.lang, current: () => stage.value.id }) : null
if (stepLog) {
	watch(() => stage.value.id, stepLog.move, { immediate: true })
	onBeforeUnmount(stepLog.stop)
}

const heading = ref(null)
const question = ref(null)
const otherApps = ref(null)
const fileInput = ref(null)
const fileError = ref("")
const notice = ref("")

// --- stage introductions ------------------------------------------------------------------------
// Each stage B–F opens with a short introduction; "Got it" shows its questions. Which stages were
// read is kept in this browser next to the answers, so going back does not show them again.

const INTROS_KEY = "phamos_configurator_intros"

function readSeen() {
	try {
		const seen = JSON.parse(storage?.getItem(INTROS_KEY) || "[]")
		return Array.isArray(seen) ? seen : []
	} catch (e) {
		return []
	}
}

const seenIntros = ref(readSeen())

function writeSeen(seen) {
	seenIntros.value = seen
	try {
		storage?.setItem(INTROS_KEY, JSON.stringify(seen))
	} catch (e) {
		// blocked storage: the introductions simply show again next time
	}
}

const showIntro = computed(() => Boolean(screen.value.key && stage.value.intro && !seenIntros.value.includes(stage.value.id)))

function focusHeading() {
	nextTick(() => heading.value?.focus?.({ preventScroll: false }))
}

function gotIt() {
	writeSeen([...seenIntros.value, stage.value.id])
	focusHeading()
}

function reopenIntro() {
	writeSeen(seenIntros.value.filter((id) => id !== stage.value.id))
	focusHeading()
}

watch(answers, () => saveProgress(storage, answers, screen.value.id), { deep: true })
watch(index, () => {
	saveProgress(storage, answers, screen.value.id)
	// The heading takes the focus, so the keys work and screen readers read the new question.
	focusHeading()
	if (typeof window !== "undefined") window.scrollTo?.(0, 0)
})

// --- navigation -----------------------------------------------------------------------------------

/** A name typed into a list counts without "Add" as well: leaving the screen keeps it (#2542). */
function keepTyped() {
	question.value?.addDraft?.()
	otherApps.value?.addDraft?.()
}

function next() {
	keepTyped()
	if (index.value < screens.value.length - 1) index.value++
}

function back() {
	keepTyped()
	if (index.value > 0) index.value--
}

// Screens that were merged into another one; saved progress may still name them (#2378).
const MERGED_SCREENS = { hosting: "operation", sla: "operation", start_date: "timeline", go_live_target: "timeline" }

function goto(id) {
	keepTyped()
	const target = screens.value.findIndex((s) => s.id === (MERGED_SCREENS[id] || id))
	if (target !== -1) index.value = target
}

function editStage(stageId) {
	const target = screens.value.findIndex((s) => s.stage === stageId && s.type !== "intro")
	if (target !== -1) index.value = target
}

// --- answers ----------------------------------------------------------------------------------------

function valueOf(s) {
	if (s.field) return answers[s.field]
	if (s.answer) return answers.answers[s.answer]
	return null
}

function setValue(s, value) {
	if (s.field) answers[s.field] = value
	else if (s.answer) answers.answers[s.answer] = value
}

function isEmpty(value) {
	return value === "" || value == null || (Array.isArray(value) && !value.length)
}

function update(value) {
	setValue(screen.value, value)
	if (!isEmpty(value)) markAnswered(answers, screen.value.key)
}

function emptyValue(s) {
	if (s.type === "number") return null
	if (s.type === "list" || s.type === "dates") return []
	return ""
}

/** Skip (unknown false) or "I don't know" (unknown true), then the next question. */
function skip(unknown) {
	const s = screen.value
	if (!s.key) return
	question.value?.clearDraft?.()
	if (s.blocks) {
		// hosting and support (#2378): each block is its own question for the skipped list and the server
		// only the blocks the visitor saw: a support table without Items was never asked
		for (const block of s.type === "operation" ? operationBlocks.value : s.blocks) {
			markSkipped(answers, block.key, unknown)
			answers[block.field] = ""
		}
		if (s.type === "timeline") for (const row of answers.modules) row.go_live_date = ""
		next()
		return
	}
	markSkipped(answers, s.key, unknown)
	// Module choices of a card grid stay; any other answer of a skipped question goes.
	if (s.type !== "cards") setValue(s, unknown && s.unknownValue ? s.unknownValue : emptyValue(s))
	if (s.type === "golive") for (const row of answers.modules) row.go_live_date = ""
	next()
}

/** Apps the catalog doesn't list (#2377): like a chosen card, they answer the screen and stay on Skip. */
function updateOther(value) {
	setValue(screen.value.other, value)
	if (!isEmpty(value)) markAnswered(answers, screen.value.key)
}

/** The slider of a card (#2381): above 0 chooses the module, 0 forgets it. */
function chooseDepth(name, value) {
	setDepth(answers, name, value)
	if (answers.modules.length) markAnswered(answers, screen.value.key)
}

function toggle(name) {
	toggleModule(answers, name)
	markAnswered(answers, screen.value.key)
}

/** The chosen modules and apps in catalog order, for the go-live table. */
const chosenModules = computed(() =>
	(props.catalog.modules || [])
		.map((m) => ({ module: m.name, title: m.title, row: answers.modules.find((r) => r.module === m.name) }))
		.filter((entry) => entry.row)
		.map((entry) => ({ module: entry.module, title: entry.title, go_live_date: entry.row.go_live_date || "" }))
)

/** When each module of a past project went live (#2571). All modules, also those the catalog doesn't offer. */
const wentLiveRows = computed(() =>
	answers.modules.map((row) => ({
		module: row.module,
		title: (props.catalog.modules || []).find((m) => m.name === row.module)?.title || row.module,
		went_live_on: row.went_live_on || "",
	}))
)

/** Start and go-live weeks from the calendar (#2379), as Mondays. */
function setRange({ start, goLive }) {
	answers.start_date = start
	answers.go_live_target = goLive
	for (const [key, value] of [["start_date", start], ["go_live_target", goLive]]) {
		if (value) markAnswered(answers, key)
	}
}

/** "As soon as possible": the start is next week; a go-live before it goes. */
function startSoon() {
	const start = toIso(addDays(mondayOf(new Date()), 7))
	setRange({ start, goLive: answers.go_live_target > start ? answers.go_live_target : "" })
}

/** The hosting and support blocks that have Items to offer (#2378). */
const operationBlocks = computed(() =>
	(screen.value.blocks || [])
		.map((block) => ({ ...block, items: props.catalog[block.source] || [] }))
		.filter((block) => block.items.length)
)

/** A row of a hosting or support table; "Not decided yet" stores "" and is an answer, not a skipped question. */
function chooseOperation(block, value, undecided) {
	answers[block.field] = value
	if (undecided) markUndecided(answers, block.key)
	else markAnswered(answers, block.key)
}

function moduleDate(name, date) {
	setModuleGoLive(answers, name, date)
	if (date) markAnswered(answers, screen.value.key)
}

const cardEntries = computed(() => {
	const s = screen.value
	if (s.type !== "cards") return []
	const modules = (props.catalog.modules || []).filter((m) =>
		s.kinds === "other" ? m.kind !== "ERPNext module" : s.kinds.includes(m.kind)
	)
	// Grouped by kind below: order the cards the same way first, so the numbers 1–9 run top to bottom.
	return (s.kinds === "other" ? groupedByKind(modules) : modules).map((module, i) => ({ module, index: i }))
})

const cardGroups = computed(() => {
	if (screen.value.kinds !== "other") return [{ label: "", entries: cardEntries.value }]
	const groups = []
	for (const entry of cardEntries.value) {
		const label = kindOf(entry.module)
		let group = groups.find((g) => g.label === label)
		if (!group) groups.push((group = { label, entries: [] }))
		group.entries.push(entry)
	}
	return groups
})

const openReason = ref("")
// Hints of the modules chosen on this screen; one per needed module, the first module that needs it names it.
const screenHints = computed(() => {
	const onScreen = new Set(cardEntries.value.map((entry) => entry.module.name))
	const seen = new Set()
	return dependencyHints(answers, props.catalog.modules || [])
		.filter((hint) => onScreen.has(hint.for) && !seen.has(hint.module) && seen.add(hint.module))
		.map((hint) => ({ ...hint, forTitle: titles.value[hint.for] || hint.for }))
})

// --- file -------------------------------------------------------------------------------------------

function moduleNames() {
	return (props.catalog.modules || []).map((m) => m.name)
}

function download() {
	keepTyped()
	const file = buildFile(answers, moduleNames())
	const url = URL.createObjectURL(new Blob([file.content], { type: "application/json" }))
	const link = document.createElement("a")
	link.href = url
	link.download = file.filename
	document.body.appendChild(link)
	link.click()
	link.remove()
	setTimeout(() => URL.revokeObjectURL(url), 1000)
}

const MAX_FILE_BYTES = 200 * 1024

async function onFile(event) {
	const file = event.target.files?.[0]
	event.target.value = ""
	fileError.value = ""
	if (!file) return
	try {
		if (file.size > MAX_FILE_BYTES) throw Object.assign(new Error("unreadable"), { code: "unreadable" })
		const offered = {
			modules: moduleNames(),
			hosting: (props.catalog.hosting || []).map((i) => i.name),
			sla: (props.catalog.sla || []).map((i) => i.name),
		}
		const { answers: loaded, dropped } = readFile(await file.text(), offered)
		Object.assign(answers, loaded)
		notice.value = dropped.length
			? __("Your answers are back. These are no longer offered and were left out: {0}", [dropped.join(", ")])
			: __("Your answers are back. Check them and change what you like.")
		goto("summary")
	} catch (e) {
		fileError.value =
			e.code === "schema"
				? __("This file was made by another version of the configurator and can't be read.")
				: __("This file can't be read. Please choose a file you downloaded here.")
	}
}

// --- staff mode (#2248) -----------------------------------------------------------------------------
// The record the answers describe is kept in this browser next to the answers; "Save" stores them on the
// server as that record's Draft configuration. Without a record the page works as for a visitor.

const RECORD_KEY = "phamos-configurator-record"

function readRecord() {
	if (!props.canDescribe) return null
	try {
		const value = JSON.parse(storage?.getItem(RECORD_KEY) || "null")
		return value && value.doctype && value.name ? value : null
	} catch (e) {
		return null
	}
}

const record = ref(readRecord())
const recordError = ref("")
const saving = ref(false)
const savingRevision = ref(false)
const revisionNote = ref("")
const revisionMessage = ref("")
const saveError = ref("")
const savedOn = ref("")

function writeRecord(value) {
	record.value = value
	try {
		if (value) storage?.setItem(RECORD_KEY, JSON.stringify(value))
		else storage?.removeItem(RECORD_KEY)
	} catch (e) {
		// blocked storage: the record is forgotten on reload, the server keeps what was saved
	}
}

const recordStatus = computed(() => {
	if (savedOn.value) return __("Saved {0}", [savedOn.value])
	if (!record.value) return ""
	return (
		{
			staff: __("Its Draft configuration is loaded."),
			visitor: __("The configuration the visitor sent is loaded. Saving changes it; its revision 1 keeps what they sent."),
			implementation: __("Prefilled from the implementation's modules."),
			empty: __("Nothing saved yet."),
		}[record.value.source] || ""
	)
})

function hasAnswers() {
	const a = answers
	return Boolean(
		a.modules.length || a.main_interest || a.start_date || a.go_live_target || a.hosting || a.sla || a.skipped.length
	)
}

/** A record from the picker ({doctype, name}), or null to work as a visitor again. Replaces the answers. */
async function pickRecord(picked) {
	recordError.value = ""
	saveError.value = ""
	savedOn.value = ""
	revisionMessage.value = ""
	revisionNote.value = ""
	if (!picked) {
		if (record.value && hasAnswers() && !window.confirm(__("Work as a visitor again? The answers on this page will be cleared."))) return
		if (record.value) Object.assign(answers, emptyAnswers())
		writeRecord(null)
		return
	}
	if (hasAnswers() && !window.confirm(__("Load {0}? The answers on this page will be replaced.", [picked.name]))) return
	try {
		const loaded = await get("phamos.configurator.staff.get_for_record", { doctype: picked.doctype, name: picked.name })
		Object.assign(answers, normalizeAnswers(loaded.answers))
		writeRecord({
			doctype: loaded.doctype,
			name: loaded.name,
			title: loaded.title,
			source: loaded.source,
			configuration: loaded.configuration,
		})
		resumeScreen.value = ""
	} catch (e) {
		recordError.value = messageOf(e) || __("The record could not be loaded. Please try again.")
	}
}

async function save() {
	if (!record.value || saving.value) return
	keepTyped()
	saving.value = true
	saveError.value = ""
	try {
		const result = await post("phamos.configurator.staff.save_for_record", {
			doctype: record.value.doctype,
			name: record.value.name,
			payload: JSON.stringify({ schema: 1, answers: normalizeAnswers(answers) }),
		})
		writeRecord({ ...record.value, source: result.source || "staff", configuration: result.configuration })
		savedOn.value = new Intl.DateTimeFormat(props.lang, { timeStyle: "short" }).format(new Date())
		return true
	} catch (e) {
		saveError.value = messageOf(e) || __("Saving did not work. Please try again.")
		return false
	} finally {
		saving.value = false
	}
}

/** Save, then keep the saved state as a revision with the optional note. */
async function saveRevision() {
	if (!record.value || savingRevision.value) return
	revisionMessage.value = ""
	if (!(await save())) return
	savingRevision.value = true
	try {
		const result = await post("phamos.configurator.revisions.save_revision", {
			configuration: record.value.configuration,
			note: revisionNote.value,
		})
		revisionMessage.value = result.message
		if (result.revision) revisionNote.value = ""
	} catch (e) {
		revisionMessage.value = messageOf(e) || __("The revision could not be saved. Please try again.")
	} finally {
		savingRevision.value = false
	}
}

function startOver() {
	if (!window.confirm(__("Start over? Your answers in this browser will be deleted."))) return
	clearProgress(storage)
	writeSeen([])
	writeRecord(null)
	savedOn.value = ""
	Object.assign(answers, emptyAnswers())
	notice.value = ""
	resumeScreen.value = ""
	index.value = 0
}

// --- keyboard ---------------------------------------------------------------------------------------

function onKeydown(event) {
	if (event.defaultPrevented) return
	const hit = shortcut(event)
	if (!hit) return
	if (showIntro.value && !["next", "back"].includes(hit.action)) return // only "Got it" or back
	if (consumesKey(hit)) event.preventDefault()
	switch (hit.action) {
		case "escape":
			// Leaves a text field, so the other keys work again.
			if (isTextField(event.target)) event.target.blur()
			return
		case "next":
			if (showIntro.value) gotIt()
			else if (screen.value.type === "intro" || screen.value.key) next()
			return
		case "back":
			back()
			return
		case "skip":
			if (screen.value.key) skip(false)
			return
		case "why":
			if (stage.value.intro) reopenIntro()
			return
		case "choose":
			if (screen.value.type === "cards") {
				const entry = cardEntries.value[hit.index]
				if (entry) toggle(entry.module.name)
			} else {
				question.value?.choose?.(hit.index)
			}
	}
}

onMounted(() => window.addEventListener("keydown", onKeydown))
onBeforeUnmount(() => window.removeEventListener("keydown", onKeydown))

defineExpose({ answers })
</script>
