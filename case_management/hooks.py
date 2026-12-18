# -*- coding: utf-8 -*-
from __future__ import unicode_literals
from . import __version__ as app_version

app_name = "case_management"
app_title = "Case Management"
app_publisher = "masonarmani38@gmail.com"
app_description = "Case Management"
app_icon = "octicon octicon-file-directory"
app_color = "grey"
app_email = "masonarmani38@gmail.com"
app_license = "MIT"

add_to_apps_screen = [
	{
		"name": app_name,
		"logo": "/assets/case_management/images/lawerp-logo.svg",
		"title": "LawERP",
		"route": "/desk/case-management/lawerp",
		"sequence_id": 2,
		# The lawerp app ships its own LawERP tile; hide this one where it is installed.
		"has_permission": "case_management.api_apps.show_app_tile",
	}
]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/case_management/css/case_management.css"
# app_include_js = "/assets/case_management/js/case_management.js"

# include js, css files in header of web template
# web_include_css = "/assets/case_management/css/case_management.css"
# web_include_js = "/assets/case_management/js/case_management.js"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
#	"Role": "home_page"
# }

# Website user home page (by function)
# get_website_user_home_page = "case_management.utils.get_home_page"

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Fixtures
#fixtures = ['Custom Field', 'Translation']
fixtures = [
	"Custom Field",
	"Role",
	"Translation",
	"Folder",
	"Folder Structure",
	"Naming Series",
	{"dt": "Custom HTML Block", "filters": [["name", "=", "LawERP Module Grid"]]},
]
# Installation
# ------------

# before_install = "case_management.install.before_install"
after_install = "case_management.legal_services.ensure_catalogue"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "case_management.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

permission_query_conditions = {
	"Matter": "case_management.case_management.doctype.matter.matter.get_permission_query_conditions",
	"Conflict Review": "case_management.case_management.doctype.conflict_review.conflict_review.get_permission_query_conditions",
	"Legal Obligation": "case_management.case_management.doctype.legal_obligation.legal_obligation.get_permission_query_conditions",
	"Obligation Reminder": "case_management.case_management.doctype.obligation_reminder.obligation_reminder.get_permission_query_conditions",
	"Fee Note": "case_management.case_management.doctype.fee_note.fee_note.get_permission_query_conditions",
	"Purchase Requisition": "case_management.case_management.doctype.purchase_requisition.purchase_requisition.get_permission_query_conditions",
	"Time Tracking": "case_management.case_management.doctype.time_tracking.time_tracking.get_permission_query_conditions",
}

has_permission = {
	"Matter": "case_management.case_management.doctype.matter.matter.has_permission",
	"Conflict Review": "case_management.case_management.doctype.conflict_review.conflict_review.has_permission",
	"Legal Obligation": "case_management.case_management.doctype.legal_obligation.legal_obligation.has_permission",
	"Obligation Reminder": "case_management.case_management.doctype.obligation_reminder.obligation_reminder.has_permission",
	"Fee Note": "case_management.case_management.doctype.fee_note.fee_note.has_permission",
	"Purchase Requisition": "case_management.case_management.doctype.purchase_requisition.purchase_requisition.has_permission",
	"Time Tracking": "case_management.case_management.doctype.time_tracking.time_tracking.has_permission",
}

# Document Events
# ---------------
# Hook on document methods and events

calendars = ["Matter"]


doc_events = {
    "Sales Invoice": {
        "on_submit": "case_management.case_management.doctype.matter.matter.invoice_update",
        "on_cancel": "case_management.case_management.doctype.matter.matter.invoice_update"
    },
    "Expense Claim": {
        "on_submit": "case_management.case_management.doctype.matter.matter.expense_update",
        "on_cancel": "case_management.case_management.doctype.matter.matter.expense_update"
    },
    "Payment Entry": {
        "on_submit": "case_management.case_management.doctype.matter.matter.payment_update",
        "on_cancel": "case_management.case_management.doctype.matter.matter.payment_cancel"
    },
    "Timesheet": {
        "on_submit": "case_management.case_management.doctype.matter.matter.timesheet_update",
        "on_cancel": "case_management.case_management.doctype.matter.matter.timesheet_update"
    },
    "Company": {
        "on_change": "case_management.case_management.api.set_translation",
    },
    "Customer": {
        "on_update": "case_management.client.update_all"
    },
    "Matter": {
        "on_update": [
            "case_management.client.update_all_matter",
            "case_management.case_management.doctype.matter.matter.drop_shares_past_wall",
        ]
    },
    "DocShare": {
        "validate": "case_management.case_management.doctype.matter.matter.validate_matter_share"
    },
    "Legal Obligation": {
        "on_update": "case_management.case_management.doctype.obligation_reminder.obligation_reminder.generate_default_reminders"
    },
    "File": {
        "validate": "case_management.client.validate_update_tabfile_private"
    }
}

# Scheduled Tasks
# ---------------

scheduler_events = {
	"cron": {
		"*/10 * * * *": [
			"case_management.case_management.doctype.obligation_reminder.obligation_reminder.process_due_reminders",
			"case_management.case_management.doctype.scheduler_heartbeat.scheduler_heartbeat.heartbeat_tick"
		]
	}
}

# Testing
# -------

# before_tests = "case_management.install.before_tests"

# Overriding Whitelisted Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "case_management.event.get_events"
# }

after_migrate = [
    "case_management.after_migrate.update_translation",
    "case_management.after_migrate.set_default_workspace",
    "case_management.legal_services.ensure_catalogue",
]