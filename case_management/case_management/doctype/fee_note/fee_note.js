// Fixed fees and disbursements: pick a Legal Services item and the row fills itself in.
frappe.ui.form.on("Fee Note", {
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
