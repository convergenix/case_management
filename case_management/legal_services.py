"""Standard catalogue of legal services that fee notes bill from.

Every firm gets the same starting list: an item group "Legal Services" with two
sub-groups, "Professional Services" (fees) and "Disbursements" (costs paid on the
client's behalf), each holding common items used by law firms worldwide. Firms
set their own prices and can add items to either group. Nothing here is firm
specific, and existing items are never changed.
"""

import frappe

ROOT_GROUP = "Legal Services"
FEES_GROUP = "Professional Services"
DISBURSEMENTS_GROUP = "Disbursements"

PROFESSIONAL_SERVICES = [
	"Legal Fees",
	"Consultation",
	"Legal Opinion",
	"Drafting",
	"Contract Review",
	"Court Appearance",
	"Arbitration and Mediation",
	"Company Formation",
	"Property Transaction",
	"Trademark Registration",
	"Due Diligence",
	"Notarial Services",
	"Retainer",
]

DISBURSEMENTS = [
	"Disbursements",
	"Court Filing Fees",
	"Search Fees",
	"Stamp Duty",
	"Registration Fees",
	"Service of Process",
	"Certified Copies",
	"Courier and Postage",
	"Travel Expenses",
	"Expert Fees",
]


def ensure_catalogue():
	"""Create the Legal Services groups and items that are missing. Safe to run on every migrate.

	A failure here is logged rather than raised, so it can never stop a migrate halfway
	through the other apps' after_migrate hooks."""
	try:
		_ensure_catalogue()
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title="Legal Services catalogue could not be created")


def _ensure_catalogue():
	if not frappe.db.exists("DocType", "Item Group") or not frappe.db.exists("Item Group", "All Item Groups"):
		return
	_ensure_group(ROOT_GROUP, "All Item Groups", is_group=1)
	_ensure_group(FEES_GROUP, ROOT_GROUP)
	_ensure_group(DISBURSEMENTS_GROUP, ROOT_GROUP)
	for name in PROFESSIONAL_SERVICES:
		ensure_item(name, FEES_GROUP)
	for name in DISBURSEMENTS:
		ensure_item(name, DISBURSEMENTS_GROUP)


def _ensure_group(name, parent, is_group=0):
	if not frappe.db.exists("Item Group", name):
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": name, "parent_item_group": parent, "is_group": is_group}
		).insert(ignore_permissions=True)


def ensure_item(name, group=FEES_GROUP):
	"""Return the item code, creating a non-stock sales service item in the group if it is missing."""
	if frappe.db.exists("Item", name):
		return name
	_ensure_group(ROOT_GROUP, "All Item Groups", is_group=1)
	_ensure_group(group, ROOT_GROUP)
	frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": name,
			"item_name": name,
			"description": name,
			"item_group": group,
			"stock_uom": "Nos",
			"is_stock_item": 0,
			"is_sales_item": 1,
			"is_purchase_item": 0,
		}
	).insert(ignore_permissions=True)
	return name


def is_disbursement(item_code):
	"""True when the item sits in the Disbursements group (or a group under it)."""
	group = frappe.db.get_value("Item", item_code, "item_group")
	if not group:
		return False
	bounds = frappe.db.get_value("Item Group", DISBURSEMENTS_GROUP, ["lft", "rgt"])
	if not bounds:
		return False
	lft = frappe.db.get_value("Item Group", group, "lft")
	return bool(lft) and bounds[0] <= lft <= bounds[1]


@frappe.whitelist()
def get_service_defaults(item_code):
	"""What a fee note charge row fills in when an item is picked: type, description and standard rate."""
	if not frappe.has_permission("Item", "read", item_code):
		frappe.throw(frappe._("Not permitted"), frappe.PermissionError)
	price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling"
	return {
		"charge_type": "Disbursement" if is_disbursement(item_code) else "Fixed fee",
		"description": frappe.db.get_value("Item", item_code, "item_name") or item_code,
		"rate": frappe.db.get_value("Item Price", {"item_code": item_code, "price_list": price_list}, "price_list_rate"),
	}
