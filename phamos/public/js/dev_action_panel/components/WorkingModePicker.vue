<script setup>
// Working Mode as a row of buttons (#2408): four values are quicker to click than a dropdown.
// Native radio inputs, so Tab enters the group and the arrow keys move inside it.
import { onMounted, ref } from "vue";
import { loadWorkingModes, presetWorkingMode, workingModeOptions } from "../workingModes.js";

const props = defineProps({
  modelValue: { type: String, default: "" },
  hint: { type: String, default: "" },
});
const emit = defineEmits(["update:modelValue"]);

// Unique per dialog, so two pickers on one page never share a radio group.
const groupName = `working-mode-${Math.random().toString(36).slice(2, 10)}`;
const options = ref([]);
const loadError = ref("");
const labels = {
  title: __("Working Mode"),
  hint: props.hint || __("Who did you work with?"),
};

onMounted(async () => {
  try {
    options.value = workingModeOptions(await loadWorkingModes(), __);
    if (!options.value.length) loadError.value = __("No Working Mode is enabled. Please ask a Projects Manager to enable one.");
    const preset = presetWorkingMode(props.modelValue, options.value);
    if (preset !== props.modelValue) emit("update:modelValue", preset);
  } catch (e) {
    loadError.value = __("Could not load the working modes. Please reload the page.");
  }
});
</script>

<template>
  <div class="wm">
    <span class="wm__label" :id="`${groupName}-label`">{{ labels.title }} <span class="wm__req">*</span></span>
    <p class="wm__hint">{{ labels.hint }}</p>
    <div class="wm__row" role="radiogroup" :aria-labelledby="`${groupName}-label`">
      <label
        v-for="opt in options"
        :key="opt.value"
        class="wm__opt"
        :class="{ 'wm__opt--active': modelValue === opt.value }"
        :title="opt.description"
      >
        <input
          type="radio"
          class="wm__radio"
          :name="groupName"
          :value="opt.value"
          :checked="modelValue === opt.value"
          @change="emit('update:modelValue', opt.value)"
        />
        <span>{{ opt.label }}</span>
      </label>
    </div>
    <p v-if="loadError" class="wm__error">{{ loadError }}</p>
  </div>
</template>

<style scoped>
.wm { display: flex; flex-direction: column; gap: 4px; }
.wm__label { font-size: 13px; font-weight: 600; color: var(--text-color); }
.wm__req { color: var(--red-500, #ef4444); margin-left: 2px; }
.wm__hint { margin: 0; font-size: 12px; color: var(--text-muted); }
/* Two by two in the dialogs, four in a row where there is room (the wide Stop panels). */
.wm { container-type: inline-size; }
.wm__row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; margin-top: 2px; }
@container (min-width: 640px) { .wm__row { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
.wm__opt {
  display: flex; align-items: center; justify-content: center;
  padding: 7px 8px; margin: 0;
  border: 1px solid var(--border-color); border-radius: 6px;
  background: var(--card-bg); cursor: pointer;
  font-size: 13px; font-weight: 600; color: var(--text-color); text-align: center; line-height: 1.25;
  transition: background 0.12s, border-color 0.12s;
}
.wm__opt:hover { background: var(--control-bg); border-color: var(--gray-400, #9ca3af); }
.wm__opt--active { background: var(--blue-50, #eff6ff); border-color: var(--blue-500, #3b82f6); color: var(--blue-700, #1d4ed8); }
.wm__opt:has(.wm__radio:focus-visible) { outline: 2px solid var(--blue-500, #3b82f6); outline-offset: 1px; }
.wm__radio { position: absolute; opacity: 0; width: 1px; height: 1px; pointer-events: none; }
.wm__error { margin: 0; font-size: 12px; color: var(--red-600, #dc2626); }
</style>
