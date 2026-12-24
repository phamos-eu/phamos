<template>
	<!--
		The space creator (#2060, #2072): a meeting space (name, Jitsi URL, chat) or the start space,
		where chips are beamed in when people come in.
	-->
	<Dialog v-model="open" :options="{ title: area?.name ? __('Edit meeting area') : __('New meeting area'), size: 'md' }">
		<template #body-content>
			<form class="space-y-3" @submit.prevent="save">
				<div class="grid grid-cols-2 gap-1 rounded-lg bg-surface-gray-2 p-1" role="radiogroup" :aria-label="__('Kind of space')">
					<button
						v-for="option in kindOptions"
						:key="option.kind"
						type="button"
						role="radio"
						:aria-checked="kind === option.kind"
						class="flex flex-1 items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-sm"
						:class="kind === option.kind ? 'bg-surface-white font-medium text-ink-gray-9 shadow-sm' : 'text-ink-gray-6 hover:text-ink-gray-8'"
						:data-testid="`area-kind-${option.kind}`"
						@click="kind = option.kind"
					>
						<FeatherIcon :name="option.icon" class="h-4 w-4" />
						{{ option.label }}
					</button>
				</div>
				<!-- The shape (#2144): a polygon from a rectangle starts with its four corners. -->
				<div class="flex items-center gap-2 text-sm" role="radiogroup" :aria-label="__('Shape')">
					<span class="text-ink-gray-6">{{ __("Shape") }}</span>
					<div class="flex gap-1 rounded-lg bg-surface-gray-2 p-1">
						<button
							v-for="option in SHAPE_OPTIONS"
							:key="option.shape"
							type="button"
							role="radio"
							:aria-checked="shape === option.shape"
							class="flex items-center gap-1.5 rounded-md px-2 py-1"
							:class="shape === option.shape ? 'bg-surface-white font-medium text-ink-gray-9 shadow-sm' : 'text-ink-gray-6 hover:text-ink-gray-8'"
							:data-testid="`area-shape-${option.shape}`"
							@click="shape = option.shape"
						>
							<svg viewBox="0 0 16 16" class="h-4 w-4" aria-hidden="true">
								<path :d="option.icon" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" />
							</svg>
							{{ option.label }}
						</button>
					</div>
				</div>
				<p v-if="shape === 'Polygon'" class="text-xs text-ink-gray-5" data-testid="area-shape-hint">
					{{ __("On the map: drag a corner to move it, click an edge to add a corner, double-click a corner to remove it.") }}
				</p>
				<FormControl
					v-model="title"
					:label="__('Name')"
					:placeholder="kind === 'Start' ? __('Entrance') : __('Standup')"
					:maxlength="60"
					autofocus
				/>
				<!-- Optional dates (#2439): planned until the start, gone into the history after the end. -->
				<div class="flex gap-2" data-testid="area-dates">
					<FormControl v-model="startDate" type="date" :label="__('Start date')" class="flex-1" />
					<FormControl v-model="endDate" type="date" :label="__('End date')" class="flex-1" />
				</div>
				<p class="text-xs text-ink-gray-5">{{ __("Both optional. Before the start it is planned; after the end it leaves the map and stays in the history.") }}</p>
				<!-- What people here book their time on (#2493); not for someone who sees no project names. -->
				<ProjectPicker v-if="projectKnown" v-model="project" :hint="projectHint" />
				<!-- Who may enter (#2442): for Map Editors and the owners of the area's space. -->
				<template v-if="canSetAccess">
				<FormControl
					v-model="who"
					type="select"
					:label="__('Who may enter')"
					:options="WHO_OPTIONS"
					data-testid="area-who-select"
				/>
				<div v-if="who === 'Selected roles'" class="space-y-1.5" data-testid="area-roles">
					<div class="flex flex-wrap gap-1">
						<span
							v-for="role in roles"
							:key="role"
							class="inline-flex items-center gap-1 rounded bg-surface-gray-2 px-2 py-0.5 text-sm text-ink-gray-8"
						>
							{{ __(role) }}
							<button type="button" class="text-ink-gray-5 hover:text-ink-gray-8" :aria-label="__('Remove')" @click="roles = roles.filter((r) => r !== role)">
								<FeatherIcon name="x" class="h-3 w-3" />
							</button>
						</span>
					</div>
					<FormControl
						:model-value="''"
						type="select"
						:options="[{ label: __('Add a role'), value: '' }, ...roleOptions.filter((o) => !roles.includes(o.value))]"
						data-testid="area-role-add"
						@update:model-value="(role) => role && !roles.includes(role) && (roles = [...roles, role])"
					/>
				</div>
				<p class="text-xs text-ink-gray-5">{{ WHO_HINTS[who] }}</p>
				</template>
				<!-- Closed to me (#2442): I never got its meeting, chat or channel, so they stay as they are. -->
				<p v-if="area?.closed" class="text-xs text-ink-gray-5" data-testid="area-closed-hint">
					{{ __("You may not enter this area, so its meeting and chat are not shown here. They stay as they are.") }}
				</p>
				<p v-if="KIND_HINTS[kind]" class="text-xs text-ink-gray-5" data-testid="area-kind-hint">
					{{ KIND_HINTS[kind] }}
				</p>
				<!-- A cockpit space (#2076): which cockpit opens here. -->
				<FormControl
					v-if="kind === 'Cockpit'"
					v-model="cockpit"
					type="select"
					:label="__('Cockpit')"
					:options="[{ label: __('Pick a cockpit'), value: '' }, ...cockpitOptions]"
					data-testid="area-cockpit-select"
				/>
				<!-- Phriend's place (#2053): Phriend stands in its middle, a bit bigger than a person. -->
				<p v-if="kind === 'Phriend'" class="text-xs text-ink-gray-5">
					{{ __("Phriend stands in the middle of this space, a little bigger than the people. A click on it does what Phriend does everywhere: report a problem, the reports here, its menu. Only one place.") }}
				</p>
				<!-- A Raven channel whose chat shows in this space; in a meeting, it is the meeting's chat.
				     Map editors only: they pick from every channel of the site (#2437). -->
				<template v-if="canEditMap && !area?.closed">
				<FormControl
					v-model="channel"
					type="select"
					:label="__('Raven channel (optional)')"
					:options="[{ label: __('No channel'), value: '' }, ...channelOptions]"
					:disabled="channelLocked"
					data-testid="area-channel-select"
				/>
				<p class="text-xs" :class="channelLocked ? 'text-ink-amber-3' : 'text-ink-gray-5'">
					{{
						channelLocked
							? __("A Raven channel needs the chat to be \"Saved\": a channel is stored and readable by its members, not only by who is in the room.")
							: __("Whoever stands here sees the channel's chat and can write in it, if Raven lets them read it.")
					}}
				</p>
				</template>
				<!-- Every kind but Start and Phriend has a meeting (optional for a meeting or cockpit space). -->
				<template v-if="kind !== 'Start' && kind !== 'Phriend' && !area?.closed">
				<FormControl
					v-model="url"
					:label="OPTIONAL_MEETING.includes(kind) ? __('Jitsi meeting URL (optional)') : __('Jitsi meeting URL')"
					placeholder="https://meet.systemli.org/FullTimeDefencesRejectOverly"
					@update:model-value="urlKnown = true"
				/>
				<p class="text-xs text-ink-gray-5">
					{{
						url || !OPTIONAL_MEETING.includes(kind)
							? __("Whoever stops inside the area joins this meeting, with microphone and camera on.")
							: hasChannel
								? __("Without a link there is no video meeting here.")
								: __("Give it a meeting link or a Raven channel.")
					}}
				</p>
				<p v-if="kind === 'Guest' || kind === 'Customer meeting'" class="text-xs text-ink-gray-5">
					{{ __("Chat: the guest chat, kept only for a short while (comes with the guest chat).") }}
				</p>
				<FormControl
					v-if="OPTIONAL_MEETING.includes(kind) && (url || chatMode !== 'Saved') && !hasChannel"
					v-model="chatMode"
					type="select"
					:label="__('Chat')"
					:options="[
						{ label: __('Saved: history is kept, can be burned'), value: 'Saved' },
						{ label: __('Not saved: deleted 10 minutes after the room empties, unless someone saves it'), value: 'Not saved' },
						{ label: __('Confidential: never stored, only live'), value: 'Confidential' },
					]"
					data-testid="area-chat-mode-select"
				/>
				</template>
				<p v-if="error" class="text-sm text-ink-red-4">{{ error }}</p>
				<button type="submit" class="hidden" />
			</form>
		</template>
		<template #actions>
			<div class="flex items-center gap-2">
				<Button v-if="area?.name" variant="subtle" theme="red" :loading="busy === 'delete'" @click="remove">
					{{ __("Delete") }}
				</Button>
				<Button class="ml-auto" variant="ghost" @click="open = false">{{ __("Cancel") }}</Button>
				<Button variant="solid" :loading="busy === 'save'" @click="save">{{ __("Save") }}</Button>
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { computed, ref, watch } from "vue"
import { Button, call, Dialog, FeatherIcon, FormControl } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { boxCorners, pointsOf, shapeOf } from "../utils/ophiceShapes.js"
import ProjectPicker from "./ProjectPicker.vue"

const props = defineProps({
	/** { name?, title?, meeting_url?, x, y, width, height } or null (closed) */
	area: { type: Object, default: null },
	/** async (values) => void; throws with a readable message */
	onSave: { type: Function, required: true },
	onDelete: { type: Function, required: true },
	/** Without the map editor role, people build meeting areas only, in their own spaces (#2437). */
	canEditMap: { type: Boolean, default: true },
	/** Map Editors and the owners of the area's space choose who may enter (#2442). */
	canSetAccess: { type: Boolean, default: false },
})
const emit = defineEmits(["close"])

const open = computed({
	get: () => Boolean(props.area),
	set: (value) => !value && emit("close"),
})
const KINDS = [
	{ kind: "Meeting", icon: "video", label: __("Meeting") },
	{ kind: "Start", icon: "log-in", label: __("Start") },
	{ kind: "Guest", icon: "user-plus", label: __("Guest area") },
	{ kind: "Customer meeting", icon: "briefcase", label: __("Customer meeting") },
	{ kind: "Cockpit", icon: "grid", label: __("Cockpit space") },
	{ kind: "Phriend", icon: "smile", label: __("Phriend") },
]
// What each kind does (#2072, #2081).
const KIND_HINTS = {
	Start: __("People coming in are beamed in here: on their first visit of the day, or when they are back after more than 5 minutes. There is only one start space."),
	Guest: __("External guests arrive here through the guest link and can only move inside it. Employees walk in and out freely and meet them in its meeting. There is only one guest area."),
	"Customer meeting": __("A meeting room for guests: employees invite a guest from the guest area to come here."),
	Cockpit: __("Stopping inside opens this cockpit, for everyone who may open it (each person can switch that off). A meeting is optional."),
}
const kindOptions = computed(() => (props.canEditMap ? KINDS : KINDS.filter((k) => k.kind === "Meeting")))
const SHAPE_OPTIONS = [
	{ shape: "Rectangle", label: __("Rectangle"), icon: "M2.5 3.5h11v9h-11z" },
	{ shape: "Ellipse", label: __("Ellipse"), icon: "M8 3.5c3 0 5.5 2 5.5 4.5S11 12.5 8 12.5 2.5 10.5 2.5 8 5 3.5 8 3.5z" },
	{ shape: "Polygon", label: __("Polygon"), icon: "M2.5 3.5h6v4h5v5h-11z" },
]
const shape = ref("Rectangle")
const kind = ref("Meeting")
const cockpit = ref("")
const cockpitOptions = ref([])
async function loadCockpits() {
	if (cockpitOptions.value.length) return
	try {
		const rows = await call("phamos.api.ophice.cockpit_choices")
		cockpitOptions.value = (rows || []).map((c) => ({ label: c.title, value: c.route }))
	} catch {
		cockpitOptions.value = []
	}
}
watch(kind, (value) => value === "Cockpit" && loadCockpits(), { immediate: true })
const WHO_OPTIONS = [
	{ label: __("Everyone"), value: "Everyone" },
	{ label: __("Employees only"), value: "Employees only" },
	{ label: __("This space's people"), value: "This space's people" },
	{ label: __("Selected roles"), value: "Selected roles" },
]
const WHO_HINTS = {
	Everyone: __("Open to everyone on the map."),
	"Employees only": __("Only employees go in; anyone else sees its outline and name."),
	"This space's people": __("Only the owners and people of this space go in; everyone else sees its outline and name. A Raven channel's members still read it in Raven."),
	"Selected roles": __("Only people with one of these roles go in; everyone else sees its outline and name. A Raven channel's members still read it in Raven."),
}
const who = ref("Everyone")
const roles = ref([])
const roleOptions = ref([])
async function loadRoles() {
	if (roleOptions.value.length) return
	try {
		const rows = await call("phamos.api.ophice_access.role_choices")
		roleOptions.value = (rows || []).map((r) => ({ label: __(r), value: r }))
	} catch {
		roleOptions.value = []
	}
}
watch(who, (value) => value === "Selected roles" && loadRoles(), { immediate: true })
const title = ref("")
const startDate = ref("")
const endDate = ref("")
const channel = ref("")
const channelOptions = ref([])
// Saving before the space's channel is known must not remove it.
const channelLoaded = ref(false)
async function loadChannels() {
	channelLoaded.value = false
	try {
		const asked = props.area
		const data = await call("phamos.api.ophice_channel.channel_choices", { area: asked?.name || null })
		channelOptions.value = (data?.channels || []).map((c) => ({ label: `#${c.channel_name}`, value: c.name }))
		// The map only knows that a space has a channel; which one comes from here.
		if (props.area !== asked) return
		if (asked?.name) channel.value = data?.current || ""
		channelLoaded.value = true
	} catch {
		channelOptions.value = []
	}
}
// The timesheet project (#2493): the map does not carry it, so it comes on its own.
const project = ref(null)
// What is offered here without one: the space's project, or its Implementation's.
const otherProject = ref(null)
// Only then the field shows and is saved; without it the area's project stays as it is.
const projectKnown = ref(false)
const projectHint = computed(() =>
	!project.value && otherProject.value
		? __("Without one, it is {0}, from the space.", [otherProject.value.project_name])
		: __("Offered in the Timer menu to whoever stands here.")
)
async function loadProject(area) {
	projectKnown.value = false
	project.value = otherProject.value = null
	if (!area) return
	const found = await call("phamos.api.ophice_timesheet.project_of_place", { area: area.name || null }).catch(() => null)
	if (props.area !== area || !found) return
	project.value = found.own
	otherProject.value = found.own ? null : found.fitting
	projectKnown.value = true
}
// Spaces whose meeting is optional (a meeting space may just hold a channel's chat).
const OPTIONAL_MEETING = ["Meeting", "Cockpit"]
// A meeting room whose chat is "Not saved" or "Confidential" gets no channel (decision on #2415).
// Without the map editor role the channel isn't loaded: the map still says whether there is one.
const hasChannel = computed(() => Boolean(channel.value || (!props.canEditMap && props.area?.has_channel)))
const channelLocked = computed(() => kind.value === "Meeting" && chatMode.value !== "Saved" && !channel.value)
const url = ref("")
const chatMode = ref("Saved")
const error = ref("")
const busy = ref("")

// Kinds that need a meeting; a cockpit space's meeting stays optional and empty (#2094).
const MEETING_KINDS = ["Meeting", "Guest", "Customer meeting"]
const urlKnown = ref(true)
const readyUrl = ref("")
watch(kind, (value) => {
	if (!readyUrl.value) return
	if (MEETING_KINDS.includes(value) && !url.value) url.value = readyUrl.value
	else if (!MEETING_KINDS.includes(value) && url.value === readyUrl.value) url.value = ""
})
// Typed over or cleared on a meeting kind: that is the editor's choice, and switching the kind
// back and forth must not bring the ready URL back. (Switching to Cockpit empties the field
// while the kind is already Cockpit, so it does not count as a choice.)
watch(url, (value) => {
	if (readyUrl.value && value !== readyUrl.value && MEETING_KINDS.includes(kind.value)) readyUrl.value = ""
})

watch(
	() => props.area,
	(area) => {
		kind.value = area?.kind || "Meeting"
		shape.value = shapeOf(area)
		cockpit.value = area?.cockpit || ""
		channel.value = ""
		// The channel list is for map editors only (#2437).
		if (area && props.canEditMap) loadChannels()
		title.value = area?.title || ""
		who.value = area?.who_may_enter || "Everyone"
		roles.value = [...(area?.enter_roles || [])]
		startDate.value = area?.start_date || ""
		endDate.value = area?.end_date || ""
		url.value = area?.meeting_url || ""
		// An existing call's link loads on its own (#2445); until then a save leaves it alone.
		urlKnown.value = !(area?.name && area.has_call)
		chatMode.value = area?.chat_mode || "Saved"
		error.value = ""
		readyUrl.value = ""
		loadProject(area)
		if (area && !area.name) prefillMeetingUrl(area)
		if (area?.name && area.has_call) loadMeetingUrl(area)
	},
	{ immediate: true }
)

/** The map carries no room names (#2445): the link of an existing area comes on its own. */
async function loadMeetingUrl(area) {
	try {
		const link = await call("phamos.api.ophice.area_meeting_url", { area: area.name })
		if (props.area !== area) return
		if (!url.value) url.value = link || ""
		urlKnown.value = true
	} catch {
		// Not mine to see: the field stays empty and the meeting stays as it is.
	}
}

/** A new space comes with a ready meeting URL with a random room (#2094); it stays editable. */
async function prefillMeetingUrl(area) {
	try {
		const ready = await call("phamos.api.ophice.new_meeting_url")
		// Only if the dialog still shows this new space and nobody typed a URL meanwhile.
		if (props.area !== area) return
		readyUrl.value = ready || ""
		if (!url.value && MEETING_KINDS.includes(kind.value)) url.value = readyUrl.value
	} catch {
		// No ready URL: the field stays empty, as before.
	}
}

async function save() {
	busy.value = "save"
	error.value = ""
	try {
		await props.onSave({
			...props.area,
			kind: kind.value,
			title: title.value,
			meeting_url: kind.value === "Start" || kind.value === "Phriend" ? "" : urlKnown.value ? url.value : undefined,
			chat_mode: chatMode.value,
			cockpit: kind.value === "Cockpit" ? cockpit.value : "",
			...(channelLoaded.value ? { raven_channel: channel.value } : {}),
			...(projectKnown.value ? { timesheet_project: project.value?.project || "" } : {}),
			shape: shape.value,
			start_date: startDate.value || "",
			end_date: endDate.value || "",
			...(props.canSetAccess ? { access: { who: who.value, roles: who.value === "Selected roles" ? roles.value : [] } } : {}),
			// A polygon keeps its corners; a rectangle or ellipse turned into one starts with its box's.
			points: shape.value === "Polygon" ? (shapeOf(props.area) === "Polygon" ? pointsOf(props.area) : boxCorners(props.area)) : [],
		})
		emit("close")
	} catch (e) {
		error.value = e?.message || __("The area could not be saved.")
	} finally {
		busy.value = ""
	}
}

async function remove() {
	busy.value = "delete"
	try {
		await props.onDelete(props.area)
		emit("close")
	} catch (e) {
		error.value = e?.message || __("The area could not be deleted.")
	} finally {
		busy.value = ""
	}
}
</script>
