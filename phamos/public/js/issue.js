frappe.ui.form.on("Issue", {
	refresh: function (frm) {
        if (!frm.doc.accounting_receipt) {
            frm.add_custom_button(__('Accounting Receipt'), () => {
                    frappe.call({
                        method: "phamos.phamos.doctype.accounting_receipt.accounting_receipt.make_accounting_receipt",
                        args: {
                            issue: frm.doc.name
                        },
                        callback(r){
                            frappe.set_route('Form', 'Accounting Receipt', r.message)
                        }
                    })
            }, __("Create"));
	    }
		phamos_add_open_in_cockpit(frm);
		phamos_add_issue_assistant_button(frm);
		phamos_show_issue_assistant_status(frm);
}
});

// What the Issue Assistant is doing with this Issue (#2278): runs are for System Managers only, so everyone
// who may read the Issue gets this line instead. It follows the run live (ai_agent_run_update).
function phamos_show_issue_assistant_status(frm) {
	if (frm.is_new()) return;
	const name = frm.doc.name;
	if (!frm.__assistant_status_listener) {
		frm.__assistant_status_listener = true;
		frappe.realtime.on("ai_agent_run_update", (data) => {
			if (data && data.reference_doctype === "Issue" && data.reference_name === frm.doc.name) {
				phamos_show_issue_assistant_status(frm);
			}
		});
	}
	frappe.call({
		method: "phamos.ai_agents.agents.issue.get_assistant_status",
		args: { issue: name },
		callback(r) {
			if (frm.doc.name !== name) return;
			const s = r.message;
			if (!s) return frm.set_intro("");
			const when = (value) => (value ? frappe.datetime.comment_when(value) : "");
			const lines = {
				Queued: [__("Issue Assistant: queued {0}. It starts when a background worker is free.", [when(s.queued_at)]), "blue"],
				Running: [__("Issue Assistant: working on it since {0}.", [when(s.started_at)]), "blue"],
				Completed: [__("Issue Assistant: done {0}. Its brief is in the Issue chat.", [when(s.finished_at)]), "green"],
				// no reason given (none stored, or not for this user): no dangling colon
				Failed: [s.error
					? __("Issue Assistant: failed {0}: {1}", [when(s.finished_at), frappe.utils.escape_html(s.error)])
					: __("Issue Assistant: failed {0}.", [when(s.finished_at)]), "red"],
			};
			// an action an AI user logged itself (#2317): say what it did, and whom it named as asking
			if (s.trigger === "External" && s.action) {
				const action = frappe.utils.escape_html(s.action);
				return frm.set_intro(s.asked_by
					? __("AI assistant, {0}, says {1} asked for it: {2}", [when(s.finished_at), frappe.utils.escape_html(s.asked_by), action])
					: __("AI assistant, {0}: {1}", [when(s.finished_at), action]), "green");
			}
			const [text, color] = lines[s.status] || [__("Issue Assistant: {0}", [s.status]), "blue"];
			frm.set_intro(text, color);
		},
	});
}

// "Open in Cockpit" (#1957): one entry per cockpit that can show this Issue, best fit first;
// each opens the cockpit's Issue page in a new tab. No fitting cockpit, no group.
function phamos_add_open_in_cockpit(frm) {
	if (frm.is_new()) return;
	const name = frm.doc.name;
	frappe.call({
		method: "phamos.api.issue_cockpits.get_issue_cockpits",
		args: { name },
		callback(r) {
			if (frm.doc.name !== name) return; // the form moved on while the call ran
			(r.message || []).forEach((cockpit) => {
				// Two refreshes of the same Issue can overlap; Frappe dedupes the toolbar entry
				// but not the mobile menu item, so drop any earlier copy first.
				frm.remove_custom_button(cockpit.label, __("Open in Cockpit"));
				frm.add_custom_button(
					cockpit.label,
					() => window.open(cockpit.url, "_blank", "noopener"),
					__("Open in Cockpit")
				);
			});
		},
	});
}

// Start the Issue Assistant by hand (testing): the dialog lists every check of the automatic
// start and of the AI gate with what would have to be set; starting is always possible, past a
// failing check it is a manual override and is recorded on the AI Agent Run.
function phamos_add_issue_assistant_button(frm) {
	if (frm.is_new() || !frm.has_perm("write")) return;
	frm.add_custom_button(__("Run Issue Assistant"), () => phamos_issue_assistant_dialog(frm));
}

function phamos_issue_assistant_dialog(frm) {
	frappe.call({
		method: "phamos.ai_agents.agents.issue.get_manual_run_info",
		args: { issue: frm.doc.name },
		callback(r) {
			const info = r.message;
			const failing = info.checks.filter((c) => !c.ok);
			const d = new frappe.ui.Dialog({
				title: __("Run Issue Assistant"),
				size: "large",
				fields: [{ fieldtype: "HTML", fieldname: "checks" }],
				primary_action_label: failing.length ? __("Start anyway") : __("Start"),
				primary_action() {
					d.disable_primary_action();
					frappe.call({
						method: "phamos.ai_agents.agents.issue.start_manual_run",
						args: { issue: frm.doc.name },
						callback(res) {
							d.hide();
							const out = res.message || {};
							if (!out.queued) {
								frappe.msgprint(
									out.reason === "already_running"
										? __("The Issue Assistant is already working on this Issue.")
										: __("The Issue Assistant could not start ({0}).", [out.reason])
								);
								return;
							}
							frappe.show_alert({
								message: out.manual_override
									? __("Issue Assistant started (manual override)")
									: __("Issue Assistant started"),
								indicator: "green",
							});
							phamos_issue_assistant_wait(frm, out.run);
						},
						always() {
							d.enable_primary_action();
						},
					});
				},
			});
			d.fields_dict.checks.$wrapper.html(phamos_issue_assistant_checks_html(info));
			d.show();
		},
	});
}

function phamos_issue_assistant_checks_html(info) {
	const esc = frappe.utils.escape_html;
	const yes_no = (ok) =>
		`<span class="indicator-pill ${ok ? "green" : "red"}">${ok ? __("Yes") : __("No")}</span>`;
	const groups = {};
	info.checks.forEach((c) => (groups[c.group] = groups[c.group] || []).push(c));
	let html = `<div class="mb-3">
		<div>${__("Would start automatically for a new Issue")}: ${yes_no(info.would_start)}</div>
		<div class="mt-1">${__("May use the AI model")}: ${yes_no(info.model_allowed)}</div>
		<div class="text-muted small mt-2">${__(
			"The automatic start runs only when an Issue is created. Starting here always works; past a red check it is recorded as a manual override."
		)}</div>
	</div>`;
	Object.entries(groups).forEach(([group, checks]) => {
		html += `<h5 class="mt-3">${esc(group)}</h5>
		<table class="table table-bordered table-sm"><thead><tr>
			<th style="width:2em"></th><th>${__("Check")}</th><th>${__("Now")}</th><th>${__("Needed to pass")}</th>
		</tr></thead><tbody>`;
		checks.forEach((c) => {
			html += `<tr>
				<td>${c.ok ? "✅" : "❌"}</td>
				<td>${esc(c.label)}</td>
				<td>${esc(c.current)}</td>
				<td class="${c.ok ? "text-muted" : ""}">${esc(c.needed)}</td>
			</tr>`;
		});
		html += "</tbody></table>";
	});
	if (info.latest_run) {
		const run = info.latest_run;
		html += `<div class="text-muted small">${__("Last run")}:
			<a href="/app/ai-agent-run/${encodeURIComponent(run.name)}">${esc(run.name)}</a>
			· ${esc(__(run.status))} · ${esc(__(run.trigger))}${run.manual_override ? " · " + __("Manual Override") : ""}
			· ${esc(frappe.datetime.str_to_user(run.creation))}</div>`;
	}
	return html;
}

// After a manual start: wait for the run (background job), then show its brief and reload the
// form, so the user sees what the assistant did. Polls instead of relying on realtime, which is
// not always running on a local bench.
function phamos_issue_assistant_wait(frm, run, tries = 0) {
	const issue = frm.doc.name;
	setTimeout(() => {
		frappe.call({
			method: "phamos.ai_agents.agents.issue.get_run_result",
			args: { run },
			callback(r) {
				const res = r.message || {};
				if (["Queued", "Running"].includes(res.status)) {
					if (tries < 60) phamos_issue_assistant_wait(frm, run, tries + 1);
					else frappe.show_alert({ message: __("The Issue Assistant is still running ({0}).", [run]), indicator: "orange" });
					return;
				}
				// the user may have moved on while the run worked: no modal on another page then
				// (cur_frm keeps the last form after leaving it, so check the route)
				const [view, doctype, name] = frappe.get_route();
				const still_here = view === "Form" && doctype === "Issue" && name === issue;
				phamos_issue_assistant_result(res, run, still_here);
				if (still_here) frm.reload_doc();
			},
		});
	}, 2000);
}

function phamos_issue_assistant_result(res, run, as_dialog) {
	const esc = frappe.utils.escape_html;
	// the run's text fields are stored HTML-escaped by Frappe; decode once before escaping for display
	const decode = (text) => $("<textarea>").html(text || "").text();
	const name = res.name || run;
	const link = `<a href="/app/ai-agent-run/${encodeURIComponent(name)}">${esc(name)}</a>`;
	// AI Agent Run ends in Completed or Failed; anything else is shown as it is, not as a failure
	const title =
		res.status === "Completed"
			? __("Issue Assistant finished")
			: res.status === "Failed"
			? __("Issue Assistant failed")
			: __("Issue Assistant: {0}", [__(res.status || "Unknown")]);
	const indicator = res.status === "Completed" ? "green" : res.status === "Failed" ? "red" : "orange";
	if (!as_dialog) {
		frappe.show_alert({ message: `${esc(title)} (${link})`, indicator }, 10);
		return;
	}
	const lines = decode(res.summary).split("\n").filter(Boolean);
	let html = `<p>${__("AI Agent Run")}: ${link} · ${esc(__(res.status || "Unknown"))}${
		res.manual_override ? " · " + __("Manual Override") : ""
	}</p>`;
	if (res.error) html += `<p class="text-danger">${esc(decode(res.error))}</p>`;
	if (lines.length) {
		html += `<p><strong>${esc(lines[0])}</strong></p><ul>${lines
			.slice(1)
			.map((l) => `<li>${esc(l)}</li>`)
			.join("")}</ul>`;
	}
	if (res.assigned && res.assigned.length) {
		html += `<p>${__("Assigned To")}: ${res.assigned.map(esc).join(", ")}</p>`;
	}
	frappe.msgprint({ title, indicator, message: html });
}
