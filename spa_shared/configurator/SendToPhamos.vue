<template>
	<!--
		"Send to phamos" (#2247): the visitor leaves their name and address, phamos.configurator.submit.submit
		turns the answers into a Lead, an Opportunity and a Sent configuration and mails the summary.
		Standalone: the configurator page (#2246) shows it in its last stage.
	-->
	<div class="send-to-phamos">
		<div v-if="sent" ref="confirmation" class="send-to-phamos-done" role="status" tabindex="-1">
			<p class="send-to-phamos-done-title">{{ __("Sent to phamos") }}</p>
			<p>{{ sentMessage }}</p>
		</div>

		<form v-else class="send-to-phamos-form" novalidate @submit.prevent="send">
			<div class="send-to-phamos-grid">
				<label class="send-to-phamos-field">
					<span>{{ __("First name") }} <span aria-hidden="true">*</span></span>
					<input v-model="contact.first_name" type="text" name="given-name" autocomplete="given-name"
						maxlength="140" required :aria-invalid="showErrors && !contact.first_name.trim()" />
				</label>
				<label class="send-to-phamos-field">
					<span>{{ __("Last name") }}</span>
					<input v-model="contact.last_name" type="text" name="family-name" autocomplete="family-name"
						maxlength="140" />
				</label>
				<label class="send-to-phamos-field">
					<span>{{ __("Email") }} <span aria-hidden="true">*</span></span>
					<input v-model="contact.email" type="email" name="email" autocomplete="email" maxlength="140"
						required :aria-invalid="showErrors && !emailValid" />
				</label>
				<label class="send-to-phamos-field">
					<span>{{ __("Company") }}</span>
					<input v-model="contact.company_name" type="text" name="organization" autocomplete="organization"
						maxlength="140" />
				</label>
				<label class="send-to-phamos-field">
					<span>{{ __("Phone") }}</span>
					<input v-model="contact.phone" type="tel" name="tel" autocomplete="tel" maxlength="40" />
				</label>
			</div>

			<!-- Honeypot: hidden from people and screen readers, filled in by simple bots. -->
			<div class="send-to-phamos-hp" aria-hidden="true">
				<label>Website <input v-model="website" type="text" name="website" tabindex="-1" autocomplete="off" /></label>
			</div>

			<p v-if="error" class="send-to-phamos-error" role="alert">{{ error }}</p>

			<button type="submit" class="send-to-phamos-button" :disabled="sending">
				{{ sending ? __("Sending…") : __("Send to phamos") }}
			</button>
			<p class="send-to-phamos-consent">
				{{ __("To prepare your quotation we will send you a few short follow-up questions by e-mail over the next weeks. You can stop them at any time with the link in each mail.") }}
				<a :href="privacyUrl" target="_blank" rel="noopener">{{ __("Privacy policy") }}</a>
			</p>
		</form>
	</div>
</template>

<script setup>
import { computed, nextTick, reactive, ref } from "vue"
import { __ } from "@spa/utils/i18n.js"

const METHOD = "phamos.configurator.submit.submit"
// Same rule of thumb as the browser's own type="email" check; the server checks again.
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

const props = defineProps({
	/** The answers object of the configurator, as in its downloaded file (schema 1). */
	answers: { type: Object, required: true },
	/** "de" or "en": language of the summary mail and PDF. */
	language: { type: String, default: "en" },
})
const emit = defineEmits(["sent"])

const contact = reactive({ first_name: "", last_name: "", email: "", company_name: "", phone: "" })
const website = ref("")
const sending = ref(false)
const sent = ref(false)
const sentMessage = ref("")
const error = ref("")
const showErrors = ref(false)
const confirmation = ref(null)

const emailValid = computed(() => EMAIL.test(contact.email.trim()))
const privacyUrl = computed(() => (props.language === "de" ? "/de/datenschutz" : "/en/privacy"))

async function send() {
	showErrors.value = true
	error.value = ""
	if (!contact.first_name.trim() || !emailValid.value) {
		error.value = __("Please enter your first name and a valid email address.")
		return
	}
	sending.value = true
	try {
		const result = await post(METHOD, {
			payload: JSON.stringify({
				schema: 1,
				answers: props.answers,
				contact: { ...contact },
				language: props.language === "de" ? "de" : "en",
				website: website.value,
			}),
		})
		sentMessage.value = result?.message || __("Thank you. We have sent you a summary by email.")
		sent.value = true
		emit("sent")
		await nextTick()
		confirmation.value?.focus()
	} catch (e) {
		error.value = messageOf(e) || __("Sending did not work. Please try again later.")
	} finally {
		sending.value = false
	}
}

/** POST to a whitelisted method; plain fetch keeps the guest page free of the whole frappe-ui bundle. */
async function post(method, args) {
	const response = await fetch(`/api/method/${method}`, {
		method: "POST",
		credentials: "same-origin",
		headers: {
			Accept: "application/json",
			"Content-Type": "application/json",
			"X-Frappe-CSRF-Token": window.csrf_token || "",
		},
		body: JSON.stringify(args),
	})
	const data = await response.json().catch(() => ({}))
	if (!response.ok) {
		let messages = []
		try {
			messages = JSON.parse(data._server_messages || "[]").map((m) => JSON.parse(m).message)
		} catch {
			messages = []
		}
		const error = new Error(String(response.status))
		error.messages = response.status === 429 ? [__("Too many requests. Please wait a moment and try again.")] : messages
		throw error
	}
	return data.message
}

function messageOf(e) {
	// The server's frappe.throw texts, collected by post().
	const messages = e?.messages
	if (Array.isArray(messages) && messages.length) return String(messages[0]).replace(/<[^>]*>/g, "")
	return ""
}
</script>

<style scoped>
.send-to-phamos-form {
	display: flex;
	flex-direction: column;
	gap: 12px;
}
.send-to-phamos-grid {
	display: grid;
	grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
	gap: 12px;
}
.send-to-phamos-field {
	display: flex;
	flex-direction: column;
	gap: 4px;
	font-size: 13px;
	color: var(--ink-gray-7);
}
.send-to-phamos-field input {
	padding: 6px 8px;
	border: 1px solid var(--outline-gray-2);
	border-radius: 6px;
	background: var(--surface-white);
	color: var(--ink-gray-9);
	font-size: 14px;
}
.send-to-phamos-field input:focus-visible {
	outline: 2px solid var(--outline-gray-4);
	outline-offset: 1px;
}
.send-to-phamos-field input[aria-invalid="true"] {
	border-color: var(--ink-red-3);
}
.send-to-phamos-hp {
	position: absolute;
	left: -10000px;
	width: 1px;
	height: 1px;
	overflow: hidden;
}
.send-to-phamos-button {
	align-self: flex-start;
	padding: 8px 16px;
	border: none;
	border-radius: 6px;
	background: var(--ink-gray-9);
	color: var(--surface-white);
	font-size: 14px;
	font-weight: 600;
	cursor: pointer;
}
.send-to-phamos-button:disabled {
	opacity: 0.6;
	cursor: default;
}
.send-to-phamos-button:focus-visible {
	outline: 2px solid var(--outline-gray-4);
	outline-offset: 2px;
}
.send-to-phamos-consent {
	margin: 0;
	font-size: 12px;
	color: var(--ink-gray-5);
}
.send-to-phamos-consent a {
	color: inherit;
	text-decoration: underline;
}
.send-to-phamos-error {
	margin: 0;
	color: var(--ink-red-4);
	font-size: 13px;
}
.send-to-phamos-done {
	padding: 12px 16px;
	border: 1px solid var(--outline-gray-2);
	border-radius: 8px;
	background: var(--surface-gray-1);
	color: var(--ink-gray-8);
}
.send-to-phamos-done:focus-visible {
	outline: 2px solid var(--outline-gray-4);
}
.send-to-phamos-done-title {
	margin: 0 0 4px;
	font-weight: 600;
}
.send-to-phamos-done p:last-child {
	margin: 0;
}
</style>
