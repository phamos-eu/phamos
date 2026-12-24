<template>
	<!--
		A space (#2436), for map editors: name, type, the Team / Department / Implementation it belongs
		to, its size and its owners. Team and Implementation spaces take their owners from the record
		(lead and co-lead, account manager); further owners are added by hand.
	-->
	<Dialog v-model="open" :options="{ title: space?.name ? __('Edit space') : __('New space'), size: 'md' }">
		<template #body-content>
			<form class="space-y-3" @submit.prevent="save">
				<div class="grid grid-cols-3 gap-1 rounded-lg bg-surface-gray-2 p-1" role="radiogroup" :aria-label="__('Type')">
					<button
						v-for="option in TYPES"
						:key="option.type"
						type="button"
						role="radio"
						:aria-checked="type === option.type"
						class="flex items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-sm"
						:class="type === option.type ? 'bg-surface-white font-medium text-ink-gray-9 shadow-sm' : 'text-ink-gray-6 hover:text-ink-gray-8'"
						:data-testid="`space-type-${option.type}`"
						@click="setType(option.type)"
					>
						<FeatherIcon :name="option.icon" class="h-4 w-4" />
						{{ option.label }}
					</button>
				</div>
				<FormControl
					v-if="LINKED.includes(type)"
					v-model="linkName"
					type="select"
					:label="TYPES.find((t) => t.type === type).label"
					:options="[{ label: __('Pick one'), value: '' }, ...recordOptions]"
					data-testid="space-link-select"
				/>
				<FormControl v-model="title" :label="__('Name')" :maxlength="60" autofocus data-testid="space-name" />
				<!-- Optional dates (#2439): planned until the start, gone into the history after the end. -->
				<div class="flex gap-2" data-testid="space-dates">
					<FormControl v-model="startDate" type="date" :label="__('Start date')" class="flex-1" />
					<FormControl v-model="endDate" type="date" :label="__('End date')" class="flex-1" />
				</div>
				<p class="text-xs text-ink-gray-5">{{ __("Both optional. Before the start it is planned; after the end it leaves the map and stays in the history.") }}</p>
				<SpaceBackground v-if="space?.name && type !== 'Office'" :space="space" @changed="emit('saved')" />
				<SpaceProject v-if="space?.name" :space="space" @changed="emit('saved')" />
				<div class="flex items-end gap-2">
					<FormControl v-model="width" type="number" :label="__('Width')" class="w-24" min="1" />
					<FormControl v-model="height" type="number" :label="__('Height')" class="w-24" min="1" />
					<Button
						v-if="sizes[type]"
						variant="ghost"
						:title="__('Default size for this type, from Ophice Settings')"
						data-testid="space-default-size"
						@click="[width, height] = sizes[type]"
					>
						{{ __("Default size") }} ({{ sizes[type][0] }} × {{ sizes[type][1] }})
					</Button>
				</div>
				<div>
					<p class="mb-1 text-xs text-ink-gray-5">{{ __("Owners") }}</p>
					<div class="flex flex-wrap gap-1" data-testid="space-owners">
						<span
							v-for="user in recordOwners"
							:key="`r-${user}`"
							class="rounded-full bg-surface-gray-2 px-2 py-0.5 text-sm text-ink-gray-7"
							:title="__('From the linked record; follows it')"
						>
							{{ nameOf(user) }}
						</span>
						<span
							v-for="user in manualOwners"
							:key="`m-${user}`"
							class="flex items-center gap-1 rounded-full bg-surface-gray-2 px-2 py-0.5 text-sm text-ink-gray-8"
						>
							{{ nameOf(user) }}
							<button type="button" class="text-ink-gray-5 hover:text-ink-gray-8" :aria-label="__('Remove')" @click="removeOwner(user)">
								<FeatherIcon name="x" class="h-3 w-3" />
							</button>
						</span>
						<span v-if="ownersAfterSave" class="text-sm text-ink-gray-5">{{ ownersAfterSave }}</span>
						<span v-else-if="!recordOwners.length && !manualOwners.length" class="text-sm text-ink-amber-3">{{ __("No owner") }}</span>
					</div>
					<FormControl
						v-model="addOwner"
						class="mt-2"
						type="select"
						:options="[{ label: __('Add an owner'), value: '' }, ...userOptions]"
						data-testid="space-add-owner"
					/>
					<p class="mt-1 text-xs text-ink-gray-5">
						{{
							type === "Team"
								? __("The team lead and co-lead are owners and follow the team.")
								: type === "Implementation"
									? __("The account manager is owner and follows the implementation.")
									: __("Owners set here. Without owners, only map editors can change the space.")
						}}
					</p>
				</div>
				<!-- Requests for more room (#2438): approve grows the space in place; decline needs a reason. -->
				<div v-for="request in requests" :key="request.name" class="rounded-md bg-surface-amber-1 p-2 text-sm" data-testid="space-room-request">
					<p class="text-ink-gray-8">
						{{ __("{0} asks for {1} × {2}", [request.full_name, request.width, request.height]) }}<span v-if="request.reason">: {{ request.reason }}</span>
					</p>
					<div class="mt-2 flex items-center gap-2">
						<!-- Enter here declines; without this it would save the whole form. -->
						<FormControl
							v-model="declineReason"
							class="flex-1"
							:placeholder="__('Reason, to decline')"
							@keydown.enter.prevent="declineReason.trim() && !busy && decide(request, 0)"
						/>
						<Button :loading="busy === `decline-${request.name}`" :disabled="!declineReason.trim()" @click="decide(request, 0)">{{ __("Decline") }}</Button>
						<Button variant="solid" :loading="busy === `approve-${request.name}`" data-testid="space-room-approve" @click="decide(request, 1)">{{ __("Approve") }}</Button>
					</div>
				</div>
				<p v-if="error" class="text-sm text-ink-red-4">{{ error }}</p>
				<button type="submit" class="hidden" />
			</form>
		</template>
		<template #actions>
			<div class="flex items-center gap-2">
				<Button v-if="space?.name" variant="subtle" theme="red" :loading="busy === 'delete'" @click="remove">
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
import { placeDefault } from "../utils/ophiceSpaces.js"
import SpaceBackground from "./SpaceBackground.vue"
import SpaceProject from "./SpaceProject.vue"

const API = "phamos.api.ophice_spaces"

const props = defineProps({
	/** { name?, space_name?, space_type?, link_name?, x, y, width, height, owners?: [{user, full_name, source}], fromClick? } or null */
	space: { type: Object, default: null },
	/** {type: [width, height]} from Ophice Settings */
	sizes: { type: Object, default: () => ({}) },
	/** The grid, to keep a space placed by a click on it when its type (and size) changes. */
	cols: { type: Number, default: 0 },
	rows: { type: Number, default: 0 },
})
const emit = defineEmits(["close", "saved"])

const open = computed({
	get: () => Boolean(props.space),
	set: (value) => !value && emit("close"),
})
const TYPES = [
	{ type: "Team", icon: "users", label: __("Team") },
	{ type: "Department", icon: "layers", label: __("Department") },
	{ type: "Implementation", icon: "box", label: __("Implementation") },
	{ type: "Personal", icon: "user", label: __("Personal") },
	{ type: "Office", icon: "home", label: __("Office") },
]
const LINKED = ["Team", "Department", "Implementation"]

const type = ref("Team")
const title = ref("")
const linkName = ref("")
const width = ref(1)
const height = ref(1)
const manualOwners = ref([])
// Where a space placed by a click sits now (it moves back onto the grid when it grows).
const place = ref(null)
const addOwner = ref("")
const records = ref([])
const users = ref([])
const error = ref("")
const busy = ref("")
const startDate = ref("")
const endDate = ref("")
const requests = ref([])
const declineReason = ref("")

async function loadRequests(space) {
	requests.value = []
	declineReason.value = ""
	if (!space?.name) return
	try {
		const found = (await call("phamos.api.ophice_space_requests.room_requests", { space: space.name })) || []
		// Another space opened meanwhile: this answer is not for it.
		if (props.space?.name === space.name) requests.value = found
	} catch {
		requests.value = []
	}
}

async function decide(request, approve) {
	busy.value = `${approve ? "approve" : "decline"}-${request.name}`
	error.value = ""
	try {
		await call("phamos.api.ophice_space_requests.decide_room_request", {
			name: request.name,
			approve,
			reason: approve ? "" : declineReason.value,
		})
		if (approve) [width.value, height.value] = [request.width, request.height]
		await loadRequests(props.space)
		emit("saved")
	} catch (e) {
		error.value = errorText(e) || __("Could not be saved.")
	} finally {
		busy.value = ""
	}
}

const recordOptions = computed(() =>
	records.value.map((r) => ({ label: r.title && r.title !== r.name ? `${r.title} (${r.name})` : r.name, value: r.name }))
)
const userOptions = computed(() =>
	users.value.filter((u) => !manualOwners.value.includes(u.name)).map((u) => ({ label: u.full_name || u.name, value: u.name }))
)
// Owners from the record are known for a saved space; a new one gets them on save.
const recordOwners = computed(() => {
	const s = props.space
	if (!s?.name || s.space_type !== type.value || (s.link_name || "") !== linkName.value) return []
	const manual = (s.owners || []).filter((o) => o.source !== "Record").map((o) => o.user)
	return (s.owners || []).filter((o) => o.source === "Record" && !manual.includes(o.user)).map((o) => o.user)
})

// A new or relinked Team / Implementation space learns its record's owners when it is saved.
const ownersAfterSave = computed(() => {
	if (recordOwners.value.length || !linkName.value) return ""
	if (type.value === "Team") return __("+ the team lead and co-lead, when saved")
	if (type.value === "Implementation") return __("+ the account manager, when saved")
	return ""
})

function nameOf(user) {
	return users.value.find((u) => u.name === user)?.full_name || (props.space?.owners || []).find((o) => o.user === user)?.full_name || user
}

async function loadChoices() {
	try {
		const data = await call(`${API}.space_choices`, { space_type: type.value })
		records.value = data?.records || []
		users.value = data?.users || []
	} catch {
		records.value = []
	}
}

function setType(value) {
	if (type.value === value) return
	type.value = value
	linkName.value = ""
	// A space placed by a click takes the type's default size, kept on the grid; a drawn one keeps
	// the size it was drawn with.
	if (place.value && props.sizes[value]) {
		const land = placeDefault(place.value, value, props.sizes, props.cols || Infinity, props.rows || Infinity)
		;[width.value, height.value] = [land.width, land.height]
		place.value = { x: land.x, y: land.y }
	}
}
watch(type, () => props.space && loadChoices())
// Picking the record names the space after it, unless a name was typed.
watch(linkName, (value, before) => {
	const label = (name) => records.value.find((r) => r.name === name)?.title || name || ""
	if (!title.value || title.value === label(before)) title.value = label(value)
})
watch(addOwner, (user) => {
	if (!user) return
	if (!manualOwners.value.includes(user)) manualOwners.value = [...manualOwners.value, user]
	addOwner.value = ""
})

function removeOwner(user) {
	manualOwners.value = manualOwners.value.filter((u) => u !== user)
}

watch(
	() => props.space,
	(space) => {
		if (!space) return
		type.value = space.space_type || "Team"
		title.value = space.space_name || ""
		startDate.value = space.start_date || ""
		endDate.value = space.end_date || ""
		linkName.value = space.link_name || ""
		width.value = space.width || 1
		height.value = space.height || 1
		manualOwners.value = (space.owners || []).filter((o) => o.source !== "Record").map((o) => o.user)
		place.value = space.fromClick ? { x: space.x, y: space.y } : null
		error.value = ""
		loadChoices()
		loadRequests(space)
	},
	{ immediate: true }
)

async function save() {
	busy.value = "save"
	error.value = ""
	try {
		await call(`${API}.save_space`, {
			name: props.space?.name || null,
			space_name: title.value,
			space_type: type.value,
			link_name: LINKED.includes(type.value) ? linkName.value : "",
			x: place.value ? place.value.x : props.space.x,
			y: place.value ? place.value.y : props.space.y,
			width: width.value,
			height: height.value,
			owners: JSON.stringify(manualOwners.value),
			start_date: startDate.value || "",
			end_date: endDate.value || "",
		})
		emit("saved")
		emit("close")
	} catch (e) {
		error.value = errorText(e) || __("The space could not be saved.")
	} finally {
		busy.value = ""
	}
}

async function remove() {
	busy.value = "delete"
	try {
		await call(`${API}.delete_space`, { name: props.space.name })
		emit("saved")
		emit("close")
	} catch (e) {
		error.value = errorText(e) || __("The space could not be deleted.")
	} finally {
		busy.value = ""
	}
}

function errorText(e) {
	const messages = e?.messages || []
	return (messages[messages.length - 1] || e?.message || "").replace(/<[^>]*>/g, "")
}
</script>
