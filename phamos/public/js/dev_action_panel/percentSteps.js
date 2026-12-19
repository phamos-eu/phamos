// The step buttons for Value Add and Percent Billable (#2407), loaded once per page from Phamos
// Settings. Until they arrive, and if the call fails, the dialogs show the default steps.
import { ref } from "vue"
import { DEFAULT_PERCENT_STEPS, STEPS_METHOD, normalizeSteps } from "./timesheetRating.js"

const steps = ref([...DEFAULT_PERCENT_STEPS])
let loading = null

export function usePercentSteps() {
	if (!loading) {
		loading = frappe
			.xcall(STEPS_METHOD)
			.then((list) => { steps.value = normalizeSteps(list) })
			.catch(() => { loading = null })
	}
	return steps
}
