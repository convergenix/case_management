// Partners approve a batch of draft billable time from the list: select rows, Actions > Approve for billing.
frappe.listview_settings["Time Tracking"] = {
	add_fields: ["wip_status", "billing"],
	get_indicator(doc) {
		const colours = { Draft: "orange", Approved: "blue", Reserved: "purple", Billed: "green", "Written Off": "gray" };
		const status = doc.wip_status || "Draft";
		return [__(status), colours[status] || "gray", "wip_status,=," + status];
	},
	onload(listview) {
		const approver = ["System Manager", "Managing Partner", "Senior Partner", "Partners"].some((r) =>
			frappe.user_roles.includes(r)
		);
		if (!approver) return;
		listview.page.add_actions_menu_item(__("Approve for billing"), () => {
			const names = listview.get_checked_items(true);
			if (!names.length) return frappe.msgprint(__("Select the time entries to approve."));
			frappe
				.xcall("case_management.case_management.doctype.time_tracking.time_tracking.approve_time_entries", { names })
				.then((r) => {
					let msg = __("{0} approved for billing.", [r.approved.length]);
					if (r.skipped.length) {
						msg += "<br>" + __("{0} skipped:", [r.skipped.length]) + "<br>" +
							r.skipped.map((s) => `${frappe.utils.escape_html(s.name)}: ${frappe.utils.escape_html(s.reason)}`).join("<br>");
					}
					frappe.msgprint(msg);
					listview.refresh();
				});
		});
	},
};
