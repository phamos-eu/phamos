// Sends a report in the background: the flow is already closed, the ball reports back.
// Several can be on their way or have failed (#2617); a click on the ball always starts a new one.
// A failed one waits in the bubble and in the menu (index.js). Its text stays in sessionStorage
// until it is sent or discarded (drafts.js); its screenshot stays in memory.

import { RequestError, call } from "./request";
import { drop_draft, keep_draft } from "./drafts";
import { escape_html } from "./util";

const METHOD = "phamos.phriend.api.create_report";
const TEST_METHOD = "phamos.phriend.api.add_test_evidence"; // a test result: a comment on a GitLab issue

export class Sender {
	constructor(phriend) {
		this.phriend = phriend;
		this.sending = new Set(); // the reports on their way
		this.failed = []; // { report, error }, the oldest first
		window.addEventListener("online", () =>
			this.failed.filter(({ error }) => error.kind === "offline").forEach((entry) => this.retry(entry))
		);
	}

	busy() {
		return Boolean(this.sending.size || this.failed.length);
	}

	// report: { draft: {title, comment, report_type, priority}, args: () => Promise<args>, canvas }
	async send(report) {
		const { ball, host, __ } = this.phriend;
		keep_draft(report.draft, host.user);
		this.sending.add(report);
		this.phriend.sync_pending();
		ball.set_busy(true);
		ball.say(escape_html(report.test ? __("Posting to GitLab…") : __("Sending…")), 0, "fingers_crossed");
		try {
			const args = report.args_value || (report.args_value = await report.args());
			const result = await call(report.test ? TEST_METHOD : METHOD, args, host.csrf_token());
			const ok = result && (report.test ? result.web_url : result.name);
			if (!ok) throw new RequestError("server", __("unexpected answer from the server"));
			this.sending.delete(report);
			drop_draft(report.id, host.user);
			this.phriend.sync_pending();
			ball.hop();
			if (report.test) {
				const status = result.status
					? ` · ${escape_html(__("status now {0}", [result.status]))}`
					: result.status_error
						? `<br>${escape_html(__("The status was not changed: {0}", [result.status_error]))}`
						: "";
				ball.say(
					`${escape_html(__("Posted to"))} <a href="${escape_html(result.web_url)}" target="_blank" rel="noopener" data-issue>${escape_html(result.reference || result.web_url)}</a>${status}`,
					result.status_error ? 0 : 10000,
					result.status_error ? "point_up" : "thumbs_up"
				);
			} else {
				// a system with a target system sends the report there and gets that Issue's address back
				const url = result.url || host.issue_url(result.name);
				// follow it where its status is shown, for users who may open the Implementation Cockpit (#1671)
				const follow =
					host.open_status && !result.url
						? ` · <button type="button" class="link" data-follow>${escape_html(__("Follow its status"))}</button>`
						: "";
				ball.say(
					`${escape_html(__("Got it! Saved as"))} <a href="${escape_html(url)}" target="_blank" rel="noopener" data-issue>${escape_html(result.name)}</a>${follow}`,
					follow ? 12000 : 8000,
					"thumbs_up"
				);
				if (follow) this.phriend.bind_bubble_link("[data-follow]", () => host.open_status({ issue: result.name }));
			}
			this.phriend.refresh_badge();
		} catch (error) {
			const e = error instanceof RequestError ? error : new RequestError("server", error && error.message);
			console.warn("Phriend: sending failed", error);
			this.sending.delete(report);
			const entry = { report, error: e };
			this.failed.push(entry);
			this.phriend.sync_pending();
			this.show_failure(entry);
		} finally {
			ball.set_busy(this.sending.size > 0);
		}
	}

	// Give up on a report that can't go out (e.g. not allowed): forget it and its draft.
	discard(entry) {
		this.take(entry);
		drop_draft(entry.report.id, this.phriend.host.user);
		this.phriend.sync_pending();
		this.phriend.ball.hide_bubble();
	}

	// Out of the failed ones: it is sent again, edited or dropped. False: it wasn't there any more.
	take(entry) {
		const i = this.failed.indexOf(entry);
		if (i >= 0) this.failed.splice(i, 1);
		return i >= 0;
	}

	retry(entry) {
		if (this.take(entry)) this.send(entry.report);
	}

	// Reopen the failed report in the flow, with its text, its own screenshot and images.
	edit(entry) {
		if (!this.failed.includes(entry)) return;
		const { draft, canvas, images } = entry.report;
		this.phriend.report({ ...draft, canvas, images, from_failed: entry });
	}

	// The oldest failed report again, after the bubble had other things to say
	remind() {
		if (this.failed.length && !this.sending.size) this.show_failure(this.failed[0]);
	}

	show_failure(entry) {
		const { error } = entry;
		const { ball, __ } = this.phriend;
		const kept = escape_html(__("Your report is kept."));
		const link = (attr, text) => `<button type="button" class="link" ${attr}>${escape_html(text)}</button>`;
		const again = link("data-retry", __("Try again"));
		const edit = link("data-edit", __("Edit"));
		const text = {
			offline: `${escape_html(__("You're offline."))} ${kept} ${escape_html(__("It goes out when you're back online."))} ${again} · ${edit}`,
			network: `${escape_html(__("The server can't be reached."))} ${kept} ${again} · ${edit}`,
			session: `${escape_html(__("Your session has expired."))} ${kept} ${escape_html(
				__("Log in again in a new tab, then try again.")
			)} <a href="/login" target="_blank" rel="noopener">${escape_html(__("Log in"))}</a> · ${again}`,
			// the page's CSRF token is old (logged in again elsewhere): only a reload gets a new one
			stale: `${escape_html(__("This page is out of date."))} ${escape_html(
				__("Reload it to send your report; the text is kept, the screenshot is not.")
			)} ${link("data-reload", __("Reload"))}`,
			forbidden: `${escape_html(__("You're not allowed to send Phriend reports."))} ${escape_html(error.message || "")} ${link("data-discard-report", __("Discard"))}`,
			server: `${escape_html(__("Sending didn't work:"))} ${escape_html(String(error.message || __("unknown error")).replace(/[.\s]+$/, ""))}. ${kept} ${again} · ${edit}`,
		}[error.kind];
		const bubble = ball.say(text, 0, "point_up");
		const on = (selector, callback) => {
			const el = bubble.querySelector(selector);
			if (el) el.addEventListener("click", callback);
		};
		on("[data-retry]", () => this.retry(entry));
		on("[data-edit]", () => this.edit(entry));
		on("[data-reload]", () => window.location.reload());
		on("[data-discard-report]", () => this.discard(entry));
	}
}
