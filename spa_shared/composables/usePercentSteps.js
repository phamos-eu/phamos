// The step buttons for Value Add and Percent Billable (#2407), loaded once per page from Phamos
// Settings and shared by every PercentInput; the default steps until then or when the call fails.
import { ref } from "vue"
import { call } from "frappe-ui"
import { DEFAULT_PERCENT_STEPS, STEPS_METHOD, normalizeSteps } from "@spa/utils/timesheetRating.js"

const steps = ref([...DEFAULT_PERCENT_STEPS])
let loading = null

export function usePercentSteps() {
	if (!loading) {
		loading = call(STEPS_METHOD)
			.then((list) => {
				steps.value = normalizeSteps(list)
			})
			.catch(() => {
				loading = null
			})
	}
	return steps
}
