# -*- coding: utf-8 -*-
from __future__ import unicode_literals
from contextlib import contextmanager

import frappe
from frappe.tests.utils import FrappeTestCase


class TestPurchaseRequisition(FrappeTestCase):
	def _make_employee(self, label, user_id=None, **fields):
		return frappe.get_doc({
			"doctype": "Employee", "first_name": label, "status": "Active",
			"user_id": user_id, "create_user_permission": 0, **fields,
		}).insert(ignore_mandatory=True)

	@contextmanager
	def _as_user(self, user):
		frappe.set_user(user)
		try:
			yield
		finally:
			frappe.set_user("Administrator")

	def _make_matter(self, label, is_restricted=0, responsible_solicitor=None):
		customer = frappe.get_doc({
			"doctype": "Customer", "customer_name": f"{label} Customer", "customer_type": "Company",
		}).insert(ignore_mandatory=True)
		self.addCleanup(frappe.delete_doc, "Customer", customer.name, force=True)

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

		matter = frappe.get_doc({
			"doctype": "Matter", "client": customer.name, "intake": intake.name, "status": "Open",
			"open_date": frappe.utils.nowdate(), "practice_area": practice_area.name,
			"transaction": f"{label} Transaction",
			"responsible_solicitor": responsible_solicitor or frappe.db.get_value("Employee", {}, "name"),
			"company": frappe.db.get_value("Company", {}, "name"), "is_restricted": is_restricted,
		}).insert()
		self.addCleanup(frappe.delete_doc, "Matter", matter.name, force=True)
		return matter

	def test_total_estimated_amount_sums_item_lines(self):
		requester = self._make_employee("PR Test Requester")
		approver = self._make_employee("PR Test Approver")
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)

		pr = frappe.get_doc({
			"doctype": "Purchase Requisition",
			"employee": requester.name,
			"approver": approver.name,
			"items": [
				{"item_description": "Laptop stand", "qty": 2, "estimated_rate": 50},
				{"item_description": "Monitor", "qty": 1, "estimated_rate": 300},
			],
		}).insert()
		self.addCleanup(frappe.delete_doc, "Purchase Requisition", pr.name, force=True)

		self.assertEqual(pr.items[0].estimated_amount, 100)
		self.assertEqual(pr.items[1].estimated_amount, 300)
		self.assertEqual(pr.total_estimated_amount, 400)

	def test_employee_and_matter_fetch_fields_populate(self):
		requester = self._make_employee("PR Fetch Requester")
		approver = self._make_employee("PR Fetch Approver")
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)

		pr = frappe.get_doc({
			"doctype": "Purchase Requisition",
			"employee": requester.name,
			"approver": approver.name,
			"items": [{"item_description": "Filing fee", "qty": 1, "estimated_rate": 75}],
		}).insert()
		self.addCleanup(frappe.delete_doc, "Purchase Requisition", pr.name, force=True)

		self.assertEqual(pr.employee_name, "PR Fetch Requester")

	def test_supplied_fetch_field_values_are_overridden_by_the_real_source(self):
		requester = self._make_employee("PR Override Requester")
		approver = self._make_employee("PR Override Approver")
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)

		real_company = frappe.db.get_value("Company", {}, "name")
		requester.company = real_company
		requester.save(ignore_permissions=True)

		matter = self._make_matter("PR Override")

		pr = frappe.get_doc({
			"doctype": "Purchase Requisition",
			"employee": requester.name,
			"approver": approver.name,
			"matter": matter.name,
			"company": "Bogus Company That Should Not Stick",
			"client": "Bogus Client That Should Not Stick",
			"items": [{"item_description": "Pens", "qty": 1, "estimated_rate": 10}],
		}).insert()
		self.addCleanup(frappe.delete_doc, "Purchase Requisition", pr.name, force=True)

		self.assertEqual(pr.company, real_company)
		self.assertEqual(pr.client, matter.client)

	def _make_requisition(self, requester, approver):
		pr = frappe.get_doc({
			"doctype": "Purchase Requisition",
			"employee": requester, "approver": approver,
			"items": [{"item_description": "Office chair", "qty": 1, "estimated_rate": 150}],
		}).insert()

		def _cleanup():
			# Several of these tests submit the requisition; delete_doc refuses
			# a submitted record regardless of force=True, so drop docstatus
			# back to Draft directly before deleting.
			frappe.db.set_value("Purchase Requisition", pr.name, "docstatus", 0)
			frappe.delete_doc("Purchase Requisition", pr.name, force=True)

		self.addCleanup(_cleanup)
		return pr

	def test_cannot_create_directly_into_approved_status(self):
		requester = self._make_employee("PR State Requester 1")
		approver = self._make_employee("PR State Approver 1")
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)

		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({
				"doctype": "Purchase Requisition",
				"employee": requester.name, "approver": approver.name,
				"approval_status": "Approved",
				"items": [{"item_description": "Office chair", "qty": 1, "estimated_rate": 150}],
			}).insert()

	def test_cannot_approve_before_submit(self):
		requester = self._make_employee("PR State Requester 2")
		approver = self._make_employee("PR State Approver 2")
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)
		pr = self._make_requisition(requester.name, approver.name)

		pr.approval_status = "Approved"
		with self.assertRaises(frappe.ValidationError):
			pr.save()

	def test_only_named_approver_or_privileged_role_can_approve(self):
		requester = self._make_employee("PR State Requester 3")
		approver = self._make_employee("PR State Approver 3")
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)
		pr = self._make_requisition(requester.name, approver.name)
		pr.submit()

		approver_user = frappe.new_doc("User")
		approver_user.email = "pr-state-approver-3@example.com"
		approver_user.first_name = "PR State Approver 3"
		approver_user.insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "User", approver_user.name, force=True)
		frappe.db.set_value("Employee", approver.name, "user_id", approver_user.name)

		# A bystander with neither the named-approver identity nor a privileged
		# role: Administrator (the default test session) holds System Manager
		# via frappe.get_roles' "Administrator gets every role" special case,
		# so it would silently pass the gate this block means to test.
		outsider_user = frappe.new_doc("User")
		outsider_user.email = "pr-state-outsider-3@example.com"
		outsider_user.first_name = "PR State Outsider 3"
		outsider_user.insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "User", outsider_user.name, force=True)

		pr.reload()
		pr.approval_status = "Approved"
		frappe.set_user(outsider_user.name)
		try:
			with self.assertRaises(frappe.ValidationError):
				pr.save()
		finally:
			frappe.set_user("Administrator")

		pr.reload()
		pr.approval_status = "Approved"
		frappe.set_user(approver_user.name)
		try:
			pr.save()
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(pr.approval_status, "Approved")

	def test_requester_cannot_approve_own_requisition_without_privileged_role(self):
		requester = self._make_employee("PR State Requester 4")
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)

		# Same reasoning as above: this must run as a genuinely non-privileged
		# user, since Administrator (the default test session) always holds
		# System Manager and would bypass the independence check. The acting
		# user is bound to the requester Employee so this test isolates the
		# independence check from the separate requester-identity check.
		outsider_user = frappe.new_doc("User")
		outsider_user.email = "pr-state-outsider-4@example.com"
		outsider_user.first_name = "PR State Outsider 4"
		outsider_user.insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "User", outsider_user.name, force=True)
		frappe.db.set_value("Employee", requester.name, "user_id", outsider_user.name)

		frappe.set_user(outsider_user.name)
		try:
			with self.assertRaises(frappe.ValidationError):
				self._make_requisition(requester.name, requester.name)
		finally:
			frappe.set_user("Administrator")

	def test_non_privileged_user_cannot_name_a_different_employee_as_requester(self):
		requester = self._make_employee("PR Identity Requester 7")
		approver = self._make_employee("PR Identity Approver 7")
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)

		# requester.user_id is left unset, so the acting user below is nobody's
		# named Employee -- creating a requisition "as" requester must fail.
		outsider_user = frappe.new_doc("User")
		outsider_user.email = "pr-identity-outsider-7@example.com"
		outsider_user.first_name = "PR Identity Outsider 7"
		outsider_user.insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "User", outsider_user.name, force=True)

		frappe.set_user(outsider_user.name)
		try:
			with self.assertRaises(frappe.ValidationError):
				self._make_requisition(requester.name, approver.name)
		finally:
			frappe.set_user("Administrator")

	def _make_user(self, label):
		user = frappe.new_doc("User")
		user.email = f"{frappe.scrub(label).replace('_', '-')}-{frappe.generate_hash(length=6)}@example.com"
		user.first_name = label
		user.insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "User", user.name, force=True)
		return user.name

	def _make_rehired_employee_pair(self, label):
		user = self._make_user(f"{label} User")
		former = self._make_employee(
			f"{label} Former", user_id=user, status="Left", relieving_date=frappe.utils.nowdate()
		)
		self.addCleanup(frappe.delete_doc, "Employee", former.name, force=True)
		current = self._make_employee(f"{label} Current", user_id=user)
		self.addCleanup(frappe.delete_doc, "Employee", current.name, force=True)
		return user, current, former

	def test_requester_cannot_name_their_own_aliased_employee_record_as_approver(self):
		user, current, former = self._make_rehired_employee_pair("PR Alias Requester 1")

		frappe.set_user(user)
		try:
			with self.assertRaises(frappe.ValidationError):
				self._make_requisition(current.name, former.name)
		finally:
			frappe.set_user("Administrator")

	def test_requester_cannot_approve_own_requisition_through_an_aliased_approver_record(self):
		user, current, former = self._make_rehired_employee_pair("PR Alias Requester 2")
		pr = self._make_requisition(current.name, former.name)
		pr.submit()

		pr.reload()
		pr.approval_status = "Approved"
		frappe.set_user(user)
		try:
			with self.assertRaises(frappe.ValidationError):
				pr.save()
		finally:
			frappe.set_user("Administrator")

	def test_rejecting_without_a_reason_is_blocked(self):
		requester = self._make_employee("PR State Requester 5")
		approver = self._make_employee("PR State Approver 5")
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)
		pr = self._make_requisition(requester.name, approver.name)
		pr.submit()

		pr.approval_status = "Rejected"
		with self.assertRaises(frappe.ValidationError):
			pr.save()

		# The failed save() above already advanced the in-memory modified
		# timestamp before the gate rejected it; reload to get a fresh
		# baseline before retrying, or the retry trips a spurious
		# TimestampMismatchError instead of actually saving.
		pr.reload()
		pr.approval_status = "Rejected"
		pr.rejection_reason = "Budget exceeded for this quarter."
		pr.save()
		self.assertEqual(pr.approval_status, "Rejected")

	def test_approval_status_cannot_change_once_decided(self):
		requester = self._make_employee("PR State Requester 6")
		approver = self._make_employee("PR State Approver 6")
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)
		pr = self._make_requisition(requester.name, approver.name)
		pr.submit()
		pr.approval_status = "Approved"
		pr.save()

		pr.approval_status = "Rejected"
		pr.rejection_reason = "Changed my mind."
		with self.assertRaises(frappe.ValidationError):
			pr.save()

	def test_rejection_reason_is_locked_once_decided_except_for_privileged_roles(self):
		requester = self._make_employee("PR Reason Requester 1")
		approver = self._make_employee("PR Reason Approver 1")
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)
		bystander = self._make_user("PR Reason Bystander 1")
		pr = self._make_requisition(requester.name, approver.name)
		pr.submit()
		pr.approval_status = "Approved"
		pr.save()

		pr.reload()
		pr.rejection_reason = "Rewritten after the fact."
		frappe.set_user(bystander)
		try:
			with self.assertRaises(frappe.ValidationError):
				pr.save()
		finally:
			frappe.set_user("Administrator")

		pr.reload()
		pr.rejection_reason = "Corrected by a Managing Partner."
		pr.save()
		self.assertEqual(
			frappe.db.get_value("Purchase Requisition", pr.name, "rejection_reason"),
			"Corrected by a Managing Partner.",
		)

	def test_amending_a_rejected_requisition_starts_a_fresh_pending_draft(self):
		requester = self._make_employee("PR Amend Requester 1")
		approver = self._make_employee("PR Amend Approver 1")
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)
		pr = self._make_requisition(requester.name, approver.name)
		pr.submit()
		pr.approval_status = "Rejected"
		pr.rejection_reason = "Quote too high."
		pr.save()
		pr.cancel()

		# Desk Amend copies every field, no_copy ones included.
		amended = frappe.copy_doc(pr)
		amended.amended_from = pr.name
		amended.docstatus = 0
		amended.insert()
		self.addCleanup(frappe.delete_doc, "Purchase Requisition", amended.name, force=True)

		self.assertEqual(amended.approval_status, "Pending")
		self.assertFalse(amended.rejection_reason)

	def test_non_matter_requisition_has_no_ethical_wall_restriction(self):
		requester = self._make_employee("PR Wall Requester 1")
		approver = self._make_employee("PR Wall Approver 1")
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)
		pr = self._make_requisition(requester.name, approver.name)

		self.assertTrue(frappe.has_permission("Purchase Requisition", doc=pr, ptype="read"))

	def test_restricted_matter_requisition_is_hidden_from_an_outsider(self):
		requester = self._make_employee("PR Wall Requester 2")
		approver = self._make_employee("PR Wall Approver 2", user_id=self._make_user("PR Wall Approver 2"))
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)
		matter = self._make_matter("PR Wall", is_restricted=1, responsible_solicitor=approver.name)

		pr = frappe.get_doc({
			"doctype": "Purchase Requisition",
			"employee": requester.name, "approver": approver.name, "matter": matter.name,
			"items": [{"item_description": "Expert witness fee", "qty": 1, "estimated_rate": 500}],
		}).insert()
		self.addCleanup(frappe.delete_doc, "Purchase Requisition", pr.name, force=True)

		outsider = self._make_user("PR Wall Outsider")
		self.assertFalse(frappe.has_permission("Purchase Requisition", doc=pr, ptype="read", user=outsider))

	def test_restricted_matter_requisition_rejects_an_approver_outside_the_wall(self):
		requester = self._make_employee("PR Wall Requester 3")
		approver = self._make_employee("PR Wall Approver 3", user_id=self._make_user("PR Wall Approver 3"))
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)
		matter = self._make_matter("PR Wall 3", is_restricted=1, responsible_solicitor=requester.name)

		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({
				"doctype": "Purchase Requisition",
				"employee": requester.name, "approver": approver.name, "matter": matter.name,
				"items": [{"item_description": "Expert witness fee", "qty": 1, "estimated_rate": 500}],
			}).insert()

	def test_non_privileged_requester_through_approval_end_to_end(self):
		# create_user_permission is deliberately left at Employee's real
		# default (1): ERPNext auto-creates a User Permission restricting each
		# employee's user to their own Employee (and Company) record, applied
		# to every doctype. ignore_user_permissions on the employee/approver
		# fields is what has to make this pass despite that. A company is
		# required here because update_user_permissions() also adds a
		# Company-scoped User Permission and throws if the employee has none.
		real_company = frappe.db.get_value("Company", {}, "name")
		requester_user = self._make_user("PR E2E Requester")
		approver_user = self._make_user("PR E2E Approver")
		bystander = self._make_user("PR E2E Bystander")
		requester = self._make_employee(
			"PR E2E Requester", user_id=requester_user, create_user_permission=1, company=real_company
		)
		approver = self._make_employee(
			"PR E2E Approver", user_id=approver_user, create_user_permission=1, company=real_company
		)
		# Employee.on_trash() doesn't clean up the User Permissions it created,
		# so do it ourselves rather than leak them past this test.
		self.addCleanup(
			frappe.db.delete, "User Permission", {"user": ["in", [requester_user, approver_user]]}
		)
		self.addCleanup(frappe.delete_doc, "Employee", requester.name, force=True)
		self.addCleanup(frappe.delete_doc, "Employee", approver.name, force=True)

		with self._as_user(requester_user):
			pr = self._make_requisition(requester.name, approver.name)
			pr.submit()

		with self._as_user(bystander):
			pr.reload()
			pr.approval_status = "Approved"
			with self.assertRaises(frappe.ValidationError):
				pr.save()

		with self._as_user(approver_user):
			pr.reload()
			pr.approval_status = "Approved"
			pr.save()

			pr.reload()
			pr.approval_status = "Rejected"
			pr.rejection_reason = "Second thoughts."
			with self.assertRaises(frappe.ValidationError):
				pr.save()

		with self._as_user(bystander):
			pr.reload()
			with self.assertRaises(frappe.ValidationError):
				pr.cancel()

		self.assertEqual(
			frappe.db.get_value("Purchase Requisition", pr.name, ["approval_status", "docstatus"]),
			("Approved", 1),
		)


class TestRequisitionApprovalLimits(FrappeTestCase):
	"""Approval limits in Requisition Settings pick the approver by amount, and an
	approved requisition can be marked paid by Accounts."""

	def setUp(self):
		self.tag = frappe.generate_hash(length=5)
		settings = frappe.get_single("Requisition Settings")
		self._saved_limits = [(r.up_to_amount, r.approver) for r in settings.approval_limits]
		self.addCleanup(self._restore_limits)

	def _restore_limits(self):
		settings = frappe.get_single("Requisition Settings")
		settings.set("approval_limits", [{"up_to_amount": a, "approver": e} for a, e in self._saved_limits])
		settings.save()

	def _user(self, label, roles=()):
		email = f"pr-limit-{label}-{self.tag}@example.com".lower().replace(" ", "-")
		user = frappe.get_doc({
			"doctype": "User", "email": email, "first_name": label, "send_welcome_email": 0,
			"roles": [{"role": r} for r in roles],
		}).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "User", user.name, force=True)
		return user.name

	def _employee(self, label, user=None):
		emp = frappe.get_doc({
			"doctype": "Employee", "first_name": f"{label} {self.tag}", "status": "Active",
			"user_id": user, "create_user_permission": 0,
		}).insert(ignore_mandatory=True)
		self.addCleanup(frappe.delete_doc, "Employee", emp.name, force=True)
		return emp.name

	def _set_limits(self, rows):
		settings = frappe.get_single("Requisition Settings")
		settings.set("approval_limits", [{"up_to_amount": a, "approver": e} for a, e in rows])
		settings.save()

	def _request(self, employee, amount, approver=None, as_user=None):
		doc = frappe.get_doc({
			"doctype": "Purchase Requisition", "employee": employee, "approver": approver,
			"items": [{"item_description": "Filing fees", "qty": 1, "estimated_rate": amount}],
		})
		if as_user:
			frappe.set_user(as_user)
		try:
			doc.insert()
		finally:
			frappe.set_user("Administrator")

		def _cleanup():
			frappe.db.set_value("Purchase Requisition", doc.name, "docstatus", 0)
			frappe.delete_doc("Purchase Requisition", doc.name, force=True)

		self.addCleanup(_cleanup)
		return doc

	def test_approver_is_picked_by_amount(self):
		head, mp = self._employee("Head"), self._employee("Managing")
		lawyer_user = self._user("Lawyer", ["Employee"])
		lawyer = self._employee("Lawyer", lawyer_user)
		self._set_limits([(None, mp), (500000, head)])

		small = self._request(lawyer, 20000, as_user=lawyer_user)
		self.assertEqual(small.approver, head)
		big = self._request(lawyer, 750000, as_user=lawyer_user)
		self.assertEqual(big.approver, mp)

	def test_requester_cannot_pick_another_approver_when_limits_are_set(self):
		head, friend = self._employee("Head2"), self._employee("Friend")
		lawyer_user = self._user("Lawyer2", ["Employee"])
		lawyer = self._employee("Lawyer2", lawyer_user)
		self._set_limits([(None, head)])
		doc = self._request(lawyer, 1000, approver=friend, as_user=lawyer_user)
		self.assertEqual(doc.approver, head)

	def test_band_approver_asking_goes_to_the_next_band(self):
		head_user = self._user("Head3", ["Employee"])
		head = self._employee("Head3", head_user)
		mp = self._employee("Managing3")
		self._set_limits([(500000, head), (None, mp)])
		doc = self._request(head, 1000, as_user=head_user)
		self.assertEqual(doc.approver, mp)

	def test_no_one_else_to_approve_is_refused(self):
		mp_user = self._user("Solo", ["Employee"])
		mp = self._employee("Solo", mp_user)
		self._set_limits([(None, mp)])
		with self.assertRaises(frappe.ValidationError):
			self._request(mp, 1000, as_user=mp_user)

	def test_only_accounts_can_mark_paid_and_paid_date_is_set(self):
		approver = self._employee("Approver5")
		requester = self._employee("Requester5")
		self._set_limits([(None, approver)])
		doc = self._request(requester, 5000)
		doc.submit()
		doc.approval_status = "Approved"
		doc.save()

		outsider = self._user("Outsider5")
		doc.reload()
		doc.approval_status = "Paid"
		frappe.set_user(outsider)
		try:
			with self.assertRaises(frappe.ValidationError):
				doc.save()
		finally:
			frappe.set_user("Administrator")

		accounts = self._user("Accounts5", ["Accounts User"])
		doc.reload()
		doc.approval_status = "Paid"
		frappe.set_user(accounts)
		try:
			doc.save(ignore_permissions=True)
		finally:
			frappe.set_user("Administrator")
		doc.reload()
		self.assertEqual(doc.approval_status, "Paid")
		self.assertEqual(str(doc.paid_on), frappe.utils.nowdate())

	def test_pending_cannot_jump_to_paid(self):
		approver = self._employee("Approver6")
		requester = self._employee("Requester6")
		self._set_limits([(None, approver)])
		doc = self._request(requester, 5000)
		doc.submit()
		doc.approval_status = "Paid"
		with self.assertRaises(frappe.ValidationError):
			doc.save()
