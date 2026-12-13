import frappe


def show_app_tile() -> bool:
	"""Show Case Management's LawERP tile only when the lawerp app is not installed."""
	return "lawerp" not in frappe.get_installed_apps()
