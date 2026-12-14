import frappe

# Custom fields from another client's app that were once exported into this app's fixtures.
# They point at a child table ("Material Request Supplier") that LawERP sites don't have,
# which breaks saving any Item Group or Material Request. Remove them only where that
# child table is missing, so a site that really has it keeps its fields.
FIELDS = (
	"Item Group-custom_supplier",
	"Item Group-custom_suppliers",
	"Material Request-custom_supplier_section",
	"Material Request-custom_supplier_table",
)


def execute():
	if frappe.db.exists("DocType", "Material Request Supplier"):
		return
	for name in FIELDS:
		if frappe.db.exists("Custom Field", name):
			frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)
