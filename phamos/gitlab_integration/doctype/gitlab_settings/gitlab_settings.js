// Copyright (c) 2025, phamos.eu and contributors
// For license information, please see license.txt

const GITLAB_UTILS = "phamos.gitlab_integration.gitlab_utils";

// These only read from GitLab. What changes GitLab, sends e-mails or blocks the site for long is a
// button in the tab "Danger Zone", with the reason in its section's description (#2512).
const GITLAB_SYNC_ACTIONS = {
	"Sync Groups": "sync_groups_only",
	"Sync Projects": "sync_projects_only",
	"Sync Milestones": "sync_gitlab_milestones_background",
	"Sync Labels": "sync_gitlab_labels_background",
};

const DANGER_BUTTONS = [
	"set_webhooks",
	"send_weekly_reports",
	"sync_all_issues",
	"backfill_label_history",
	"backfill_milestone_history",
	"backfill_issue_comments",
];

frappe.ui.form.on("GitLab Settings", {
	refresh(frm) {
		for (const [label, method] of Object.entries(GITLAB_SYNC_ACTIONS)) {
			frm.add_custom_button(
				__(label),
				() => run_gitlab_action(`${GITLAB_UTILS}.${method}`, __(label)),
				__("GitLab Sync")
			);
		}
		for (const fieldname of DANGER_BUTTONS) {
			frm.get_field(fieldname).$input?.removeClass("btn-default btn-xs").addClass("btn-danger btn-sm");
		}
	},

	async set_webhooks(frm) {
		if (has_unsaved_changes(frm)) return;
		const { message: projects } = await frappe.call(
			"phamos.gitlab_integration.doctype.gitlab_settings.gitlab_settings.count_gitlab_projects"
		);
		ask_before(
			__("Set Webhooks"),
			__("This changes the webhooks of {0} projects on {1}. They will send their events to {2}.", [
				`<b>${projects}</b>`,
				address(frm.doc.gitlab_url),
				address(frm.doc.webhook_base_url),
			]),
			`${GITLAB_UTILS}.register_webhooks_for_all_projects`
		);
	},

	send_weekly_reports(frm) {
		if (has_unsaved_changes(frm)) return;
		ask_before(
			__("Send Weekly Reports Now"),
			__(
				"This sends real e-mails to every stakeholder with 'Weekly Report', on all Implementations. They can't be taken back."
			),
			"phamos.gitlab_integration.generate_weekly_report.send_weekly_reports_for_all_implementations_background"
		);
	},

	sync_all_issues(frm) {
		if (has_unsaved_changes(frm)) return;
		ask_before(
			__("Sync All Issues"),
			__(
				"This loads every issue of every project from GitLab, in the background. Newsletters and other long jobs may have to wait until it is done."
			),
			`${GITLAB_UTILS}.sync_all_issues_background`
		);
	},

	backfill_label_history(frm) {
		if (has_unsaved_changes(frm)) return;
		ask_before(
			__("Backfill Label History"),
			__(
				"This runs in the background for up to 4 hours. Newsletters and other long jobs may have to wait until it is done."
			),
			"phamos.gitlab_integration.label_ledger.backfill_label_ledger_background"
		);
	},

	backfill_milestone_history(frm) {
		if (has_unsaved_changes(frm)) return;
		ask_before(
			__("Backfill Milestone History"),
			__(
				"This runs in the background for up to 4 hours. Newsletters and other long jobs may have to wait until it is done."
			),
			"phamos.gitlab_integration.milestone_ledger.backfill_milestone_ledger_background"
		);
	},

	backfill_issue_comments(frm) {
		if (has_unsaved_changes(frm)) return;
		ask_before(
			__("Backfill Issue Comments"),
			__(
				"This runs in the background for up to 1 hour. Newsletters and other long jobs may have to wait until it is done."
			),
			`${GITLAB_UTILS}.backfill_issue_comments_background`
		);
	},
});

// The actions use the saved values, so what is on the screen has to be saved first.
function has_unsaved_changes(frm) {
	if (!frm.is_dirty()) return false;
	frappe.msgprint(__("Save GitLab Settings first: this uses the saved values."));
	return true;
}

function ask_before(label, message, method) {
	frappe.warn(`${label}?`, message, () => run_gitlab_action(method, label), label);
}

function run_gitlab_action(method, label) {
	frappe.call({
		method,
		freeze: true,
		freeze_message: `${label} …`,
		callback: (r) => {
			// background actions answer {status, message}, the others a text
			const answer = r.message?.message || r.message;
			const text = answer && typeof answer === "string" ? frappe.utils.escape_html(answer) : __("Done");
			frappe.msgprint({ title: label, message: text.replace(/\n/g, "<br>") });
		},
	});
}

function address(url) {
	return `<b>${frappe.utils.escape_html(url || __("(not set)"))}</b>`;
}
