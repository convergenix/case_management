# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import nowdate


class TestTimeTrackingWip(FrappeTestCase):
	def _make_matter(self, label="WIP Test"):
		customer = frappe.get_doc({
			"doctype": "Customer", "customer_name": f"{label} Customer", "customer_type": "Company",
		}).insert(ignore_mandatory=True)
		self.addCleanup(frappe.delete_doc, "Customer", customer.name, force=True)

		billing = frappe.get_doc({
			"doctype": "Billing Details", "customer": customer.name,
			"billing_rate": 80000, "billing_currency": "NGN",
		}).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "Billing Details", billing.name, force=True)

		client = frappe.get_doc({
			"doctype": "Legal Party", "party_name": f"{label} Client", "party_type": "Organization",
		}).insert()
		self.addCleanup(frappe.delete_doc, "Legal Party", client.name, force=True)

		intake = frappe.get_doc({
			"doctype": "Intake", "proposed_client": client.name, "scope": "Advisory",
			"parties": [{"legal_party": client.name, "role": "Proposed Client"}],
		}).insert()
		self.addCleanup(frappe.delete_doc, "Intake", intake.name, force=True)

		from case_management.case_management.doctype.conflict_review.conflict_review import run_conflict_search
		review_name = run_conflict_search(intake.name)
		self.addCleanup(frappe.delete_doc, "Conflict Review", review_name, force=True)
		review = frappe.get_doc("Conflict Review", review_name)
		review.decision = "Clear"
		review.save()
		intake.status = "Under Review"
		intake.save()
		intake.status = "Approved"
		intake.save()

		practice_area = frappe.get_doc({"doctype": "Practice Area", "practice_area": f"{label} Practice Area"}).insert()
		self.addCleanup(frappe.delete_doc, "Practice Area", practice_area.name, force=True)

		employee = frappe.db.get_value("Employee", {}, "name")
		if not employee:
			employee = frappe.get_doc({
				"doctype": "Employee", "employee_name": f"{label} Solicitor", "status": "Active",
			}).insert(ignore_mandatory=True).name

		matter = frappe.get_doc({
			"doctype": "Matter", "client": customer.name, "intake": intake.name, "status": "Open",
			"open_date": nowdate(), "practice_area": practice_area.name,
			"transaction": f"{label} Transaction", "responsible_solicitor": employee,
		}).insert()
		self.addCleanup(frappe.delete_doc, "Matter", matter.name, force=True)
		return matter, employee

	def _make_time_entry(self, matter, employee, hours=3.5, billing="Billable"):
		entry = frappe.get_doc({
			"doctype": "Time Tracking", "matter": matter.name, "date": nowdate(),
			"time": hours, "billing": billing, "notes": "Drafting", "employee": employee,
		}).insert()
		self.addCleanup(frappe.delete_doc, "Time Tracking", entry.name, force=True)
		return entry

	def test_new_time_entry_defaults_to_draft_wip_status(self):
		matter, employee = self._make_matter()
		entry = self._make_time_entry(matter, employee)
		self.assertEqual(entry.wip_status, "Draft")

	def test_approving_a_billable_entry_snapshots_rate_and_amount(self):
		matter, employee = self._make_matter()
		entry = self._make_time_entry(matter, employee, hours=3.5)

		from case_management.case_management.doctype.time_tracking.time_tracking import approve_time_entry
		approve_time_entry(entry.name)

		entry.reload()
		self.assertEqual(entry.wip_status, "Approved")
		self.assertEqual(float(entry.approved_rate), 80000.0)
		self.assertEqual(entry.approved_currency, "NGN")
		self.assertEqual(float(entry.approved_amount), 280000.0)
		self.assertEqual(entry.approved_by, "Administrator")

	def test_approving_a_non_billable_entry_is_rejected(self):
		matter, employee = self._make_matter()
		entry = self._make_time_entry(matter, employee, billing="Non-Billable")

		from case_management.case_management.doctype.time_tracking.time_tracking import approve_time_entry
		with self.assertRaises(frappe.ValidationError):
			approve_time_entry(entry.name)

	def test_direct_creation_with_approved_wip_status_is_forced_back_to_draft(self):
		matter, employee = self._make_matter()
		entry = frappe.get_doc({
			"doctype": "Time Tracking", "matter": matter.name, "date": nowdate(),
			"time": 1, "billing": "Billable", "notes": "x", "employee": employee,
			"wip_status": "Approved", "approved_rate": 999, "approved_amount": 999,
		}).insert()
		self.addCleanup(frappe.delete_doc, "Time Tracking", entry.name, force=True)

		self.assertEqual(entry.wip_status, "Draft")
		self.assertFalse(entry.approved_rate)
		self.assertFalse(entry.approved_amount)

	def test_approving_a_submitted_entry_is_rejected(self):
		matter, employee = self._make_matter()
		entry = self._make_time_entry(matter, employee)
		entry.submit()
		self.addCleanup(self._cancel_time_entry, entry.name)

		from case_management.case_management.doctype.time_tracking.time_tracking import approve_time_entry
		with self.assertRaises(frappe.ValidationError):
			approve_time_entry(entry.name)

	def _cancel_time_entry(self, name):
		doc = frappe.get_doc("Time Tracking", name)
		if doc.docstatus == 1:
			doc.cancel()

	def test_editing_approved_amount_after_approval_is_rejected(self):
		matter, employee = self._make_matter()
		entry = self._make_time_entry(matter, employee, hours=2)

		from case_management.case_management.doctype.time_tracking.time_tracking import approve_time_entry
		approve_time_entry(entry.name)
		entry.reload()

		entry.approved_amount = float(entry.approved_amount) + 1
		with self.assertRaises(frappe.ValidationError):
			entry.save()

	def test_rate_change_after_approval_does_not_rewrite_approved_amount(self):
		matter, employee = self._make_matter()
		entry = self._make_time_entry(matter, employee, hours=2)

		from case_management.case_management.doctype.time_tracking.time_tracking import approve_time_entry
		approve_time_entry(entry.name)
		entry.reload()
		original_amount = float(entry.approved_amount)

		frappe.db.set_value("Billing Details", {"customer": frappe.db.get_value("Matter", matter.name, "client")}, "billing_rate", 999999)

		entry.reload()
		self.assertEqual(float(entry.approved_amount), original_amount)

	def _lawyer(self, label):
		email = f"tt-{frappe.scrub(label)}-{frappe.generate_hash(length=5)}@example.com".replace("_", "-")
		frappe.get_doc({
			"doctype": "User", "email": email, "first_name": label, "send_welcome_email": 0,
			"roles": [{"role": "Lawyer"}],
		}).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "User", email, force=True)
		return email

	def test_only_a_partner_can_approve_time(self):
		matter, employee = self._make_matter("WIP Approver Role")
		entry = self._make_time_entry(matter, employee)
		lawyer = self._lawyer("Not A Partner")
		from case_management.case_management.doctype.time_tracking.time_tracking import approve_time_entry
		frappe.set_user(lawyer)
		try:
			with self.assertRaises(frappe.PermissionError):
				approve_time_entry(entry.name)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Time Tracking", entry.name, "wip_status"), "Draft")

	def test_time_follows_matter_visibility(self):
		matter, employee = self._make_matter("WIP Visibility")
		entry = self._make_time_entry(matter, employee)
		outsider = self._lawyer("Outsider")
		frappe.set_user(outsider)
		try:
			self.assertFalse(frappe.has_permission("Time Tracking", "read", doc=entry))
			self.assertNotIn(entry.name, frappe.get_list("Time Tracking", pluck="name", limit_page_length=0))
		finally:
			frappe.set_user("Administrator")

	def test_everyone_sees_their_own_time(self):
		matter, employee = self._make_matter("WIP Own Time")
		entry = self._make_time_entry(matter, employee)
		lawyer = self._lawyer("Own Time")
		frappe.db.set_value("Time Tracking", entry.name, "owner", lawyer)
		entry.reload()
		frappe.set_user(lawyer)
		try:
			self.assertTrue(frappe.has_permission("Time Tracking", "read", doc=entry))
			self.assertIn(entry.name, frappe.get_list("Time Tracking", pluck="name", limit_page_length=0))
		finally:
			frappe.set_user("Administrator")
