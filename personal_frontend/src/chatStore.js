// The Personal Cockpit's chat (#2473): the Raven channel linked in Cockpit Settings, e.g. the
// Town Square. Loaded once at start; the sidebar shows "Chat" only while one is linked.
import { ref } from "vue"
import { call } from "frappe-ui"
import spaConfig from "./config"

export const hasChat = ref(false)

export function loadChat() {
	return call(`${spaConfig.api}.has_chat`)
		.then((linked) => {
			hasChat.value = Boolean(linked)
		})
		.catch(() => {
			hasChat.value = false
		})
}
