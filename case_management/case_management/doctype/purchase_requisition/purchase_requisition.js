// Purchase Requisition: request funds, one approver approves or rejects, Accounts marks it paid.
frappe.ui.form.on("Purchase Requisition", {
	onload(frm) {
		if (frm.is_new() && !frm.doc.employee) {
			frappe.db.get_value("Employee", { user_id: frappe.session.user }, "name").then((r) => {
				if (r.message && r.message.name) frm.set_value("employee", r.message.name);
			});
		}
	},

	refresh(frm) {
		frappe
			.xcall("case_management.case_management.doctype.purchase_requisition.purchase_requisition.uses_approval_limits")
			.then((uses) => {
				frm.set_df_property("approver", "read_only", uses ? 1 : 0);
				if (uses && frm.doc.docstatus === 0) {
					frm.set_df_property("approver", "description", __("Picked from the firm's Approval limits when you save."));
				}
			});

		if (frm.doc.docstatus !== 1) return;
		const me = frappe.session.user;
		const roles = frappe.user_roles;
		const privileged = roles.includes("Managing Partner") || roles.includes("System Manager");

		if (frm.doc.approval_status === "Pending") {
			frappe.db.get_value("Employee", frm.doc.approver, "user_id").then((r) => {
				const is_approver = r.message && r.message.user_id === me;
				if (!is_approver && !privileged) return;
				frm.add_custom_button(__("Approve"), () => set_status(frm, "Approved")).addClass("btn-primary");
				frm.add_custom_button(__("Reject"), () =>
					frappe.prompt(
						{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
						(v) => set_status(frm, "Rejected", v.reason),
						__("Reject requisition"),
						__("Reject")
					)
				);
			});
		}

		const pays = privileged || roles.includes("Accounts Manager") || roles.includes("Accounts User");
		if (frm.doc.approval_status === "Approved" && pays) {
			frm.add_custom_button(__("Mark as paid"), () => set_status(frm, "Paid")).addClass("btn-primary");
		}
	},
});

function set_status(frm, status, reason) {
	frm.set_value("approval_status", status);
	if (reason) frm.set_value("rejection_reason", reason);
	frm.save("Update");
}
