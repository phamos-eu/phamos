<template>
	<Button v-if="variant !== 'link'" variant="solid" :loading="busy" @click="remove">
		<template #prefix><FeatherIcon name="trash-2" class="h-4 w-4" /></template>
		{{ __("Delete Idea") }}
	</button>
</template>
