// Fixed fees and disbursements: pick a Legal Services item and the row fills itself in.
// Review buttons: lawyer sends to partner, partner sends to finance, Accounts approve and invoice.
const FEE_NOTE_METHOD = "case_management.case_management.doctype.fee_note.fee_note.";

frappe.ui.form.on("Fee Note", {
	refresh(frm) {
		if (frm.is_new()) return;
		const roles = frappe.user_roles;
		const has = (...names) => names.some((r) => roles.includes(r));
		const privileged = has("System Manager", "Managing Partner");
		const partner = privileged || has("Senior Partner", "Partners");
		const accounts = privileged || has("Accounts User", "Accounts Manager");
		const status = frm.doc.status;

		const move = (action, reason) =>
			frappe
				.xcall(FEE_NOTE_METHOD + "move_fee_note", { fee_note: frm.doc.name, action, reason })
				.then((s) => {
					frappe.show_alert({ message: __("Fee note is now {0}", [__(s)]), indicator: "green" });
					frm.reload_doc();
				});
		const ret = () =>
			frappe.prompt(
				{ fieldname: "reason", fieldtype: "Small Text", label: __("What needs changing?"), reqd: 1 },
				(v) => move("return", v.reason),
				__("Return fee note"),
				__("Return")
			);

		if (["Draft", "Returned"].includes(status)) {
			frm.add_custom_button(__("Send to partner"), () => move("send_to_partner")).addClass("btn-primary");
		}
		if (status === "Partner Review" && partner) {
			frm.add_custom_button(__("Send to finance"), () => move("send_to_finance")).addClass("btn-primary");
			frm.add_custom_button(__("Return"), ret);
		}
		if (status === "Finance Review" && accounts) {
			frm.add_custom_button(__("Approve"), () => move("approve")).addClass("btn-primary");
			frm.add_custom_button(__("Return"), ret);
		}
		if (status === "Approved" && accounts && !frm.doc.native_invoice) {
			frm.add_custom_button(__("Create invoice"), () =>
				frappe.confirm(__("Post a sales invoice for this fee note? This can only be done once."), () =>
					frappe
						.xcall(FEE_NOTE_METHOD + "convert_fee_note", {
							fee_note: frm.doc.name,
							idempotency_key: frappe.utils.get_random(16),
						})
						.then((invoice) => {
							frm.reload_doc();
							frappe.show_alert({ message: __("Invoice {0} created", [invoice]), indicator: "green" });
						})
				)
			).addClass("btn-primary");
		}
		if (frm.doc.native_invoice) {
			frm.add_custom_button(__("Open invoice"), () => frappe.set_route("Form", "Sales Invoice", frm.doc.native_invoice));
		}
	},

	setup(frm) {
		frm.set_query("item", "charges", () => ({
			filters: {
				item_group: ["descendants of (inclusive)", "Legal Services"],
				disabled: 0,
				is_sales_item: 1,
			},
		}));
	},
});

frappe.ui.form.on("Fee Note Charge", {
	item(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.item) return;
		frappe.call({
			method: "case_management.legal_services.get_service_defaults",
			args: { item_code: row.item },
			callback: ({ message }) => {
				if (!message) return;
				frappe.model.set_value(cdt, cdn, "charge_type", message.charge_type);
				if (!row.description) frappe.model.set_value(cdt, cdn, "description", message.description);
				if (message.rate && !row.rate) frappe.model.set_value(cdt, cdn, "rate", message.rate);
			},
		});
	},
	qty: update_amount,
	rate: update_amount,
	charges_remove(frm) {
		update_total(frm);
	},
});

function update_amount(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	frappe.model.set_value(cdt, cdn, "amount", flt(row.qty || 1) * flt(row.rate));
	update_total(frm);
}

function update_total(frm) {
	const time = (frm.doc.lines || []).reduce((sum, r) => sum + flt(r.amount), 0);
	const charges = (frm.doc.charges || []).reduce((sum, r) => sum + flt(r.amount), 0);
	frm.set_value("total_amount", time + charges);
}
