# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, now_datetime, nowdate


class TestMatterAccessControl(FrappeTestCase):
	def setUp(self):
		if not frappe.db.exists("Role", "Conflicts Reviewer"):
			frappe.get_doc({"doctype": "Role", "role_name": "Conflicts Reviewer"}).insert(
				ignore_permissions=True
			)

	def _make_party(self, name):
		party = frappe.get_doc({
			"doctype": "Legal Party",
			"party_name": name,
			"party_type": "Organization",
		}).insert()
		self.addCleanup(frappe.delete_doc, "Legal Party", party.name, force=True)
		return party

	def _make_customer(self, label):
		customer = frappe.get_doc({
			"doctype": "Customer",
			"customer_name": f"{label} Customer",
			"customer_type": "Company",
		}).insert(ignore_mandatory=True)
		self.addCleanup(frappe.delete_doc, "Customer", customer.name, force=True)
		return customer

	def _make_practice_area(self, label):
		practice_area = frappe.get_doc({
			"doctype": "Practice Area",
			"practice_area": f"{label} Practice Area",
		}).insert()
		self.addCleanup(frappe.delete_doc, "Practice Area", practice_area.name, force=True)
		return practice_area

	def _get_employee(self):
		employee = frappe.db.get_value("Employee", {}, "name")
		if not employee:
			employee = frappe.get_doc({
				"doctype": "Employee",
				"employee_name": "Test Solicitor",
				"status": "Active",
			}).insert(ignore_mandatory=True).name
		return employee

	def _matter_base_fields(self, label):
		practice_area = self._make_practice_area(label)
		return {
			"open_date": nowdate(),
			"practice_area": practice_area.name,
			"transaction": f"{label} Transaction",
			"responsible_solicitor": self._get_employee(),
		}

	def _make_approved_intake(self, label):
		client = self._make_party(f"{label} Client")
		intake = frappe.get_doc({
			"doctype": "Intake",
			"proposed_client": client.name,
			"scope": "General advisory",
			"parties": [{"legal_party": client.name, "role": "Proposed Client"}],
		}).insert()
		self.addCleanup(frappe.delete_doc, "Intake", intake.name, force=True)

		review = frappe.get_doc({
			"doctype": "Conflict Review",
			"intake": intake.name,
			"party_set_hash": intake.get_party_set_hash(),
			"search_timestamp": now_datetime(),
			"searched_by": "Administrator",
			"decision": "Clear",
		}).insert()
		self.addCleanup(frappe.delete_doc, "Conflict Review", review.name, force=True)

		intake.status = "Under Review"
		intake.save()
		intake.status = "Approved"
		intake.save()
		return intake

	def _make_matter_owned_by(self, user, label):
		# Mirrors the ownership dance explained in
		# test_restricted_matter_excluded_from_list_for_unrelated_user: the user
		# opens the matter themselves while it is still unrestricted, so the only
		# thing that changes between the "before" and "after" assertions is
		# is_restricted.
		intake = self._make_approved_intake(label)
		customer = self._make_customer(label)
		frappe.set_user(user)
		try:
			matter = frappe.get_doc({
				"doctype": "Matter",
				"client": customer.name,
				"intake": intake.name,
				"status": "Open",
				"is_restricted": 0,
				**self._matter_base_fields(label),
			}).insert()
		finally:
			frappe.set_user("Administrator")
		self.addCleanup(frappe.delete_doc, "Matter", matter.name, force=True)
		return matter

	def _make_outsider(self, email):
		if not frappe.db.exists("User", email):
			frappe.get_doc({
				"doctype": "User",
				"email": email,
				"first_name": "Outsider",
				"send_welcome_email": 0,
				"roles": [{"role": "Lawyer Manager"}],
			}).insert(ignore_permissions=True)
			self.addCleanup(frappe.delete_doc, "User", email, force=True)
		return email

	def _make_employee_for(self, user, label):
		existing = frappe.db.get_value("Employee", {"user_id": user}, "name")
		if existing:
			return frappe.get_doc("Employee", existing)
		template = frappe.get_doc("Employee", self._get_employee())
		employee = frappe.get_doc({
			"doctype": "Employee",
			"employee_name": label,
			"status": "Active",
			"user_id": user,
			"company": template.company,
			"date_of_joining": template.date_of_joining,
			"date_of_birth": template.date_of_birth,
			"gender": template.gender,
		}).insert(ignore_mandatory=True)
		self.addCleanup(frappe.delete_doc, "Employee", employee.name, force=True)
		return employee

	def test_team_member_without_ownership_sees_restricted_matter_but_not_others(self):
		"""A lawyer on a matter's legal team sees it, restricted or not; a matter they
		neither created, were shared, nor are on the team of stays invisible."""
		team_user = self._make_outsider("test_team_member_non_owner@example.com")
		team_employee = self._make_employee_for(team_user, "Team Member Under Test")

		intake = self._make_approved_intake("Team Allowance")
		customer = self._make_customer("Team Allowance")
		base_fields = self._matter_base_fields("Team Allowance")
		# Must not be the team member, so only the legal-team path grants access.
		base_fields["responsible_solicitor"] = frappe.db.get_value(
			"Employee", {"name": ["!=", team_employee.name]}, "name"
		)
		matter = frappe.get_doc({
			"doctype": "Matter",
			"client": customer.name,
			"intake": intake.name,
			"status": "Open",
			"is_restricted": 1,
			"legal_team": [{
				"employee": team_employee.name,
				"employee_type": frappe.db.get_value("Designation", {}, "name"),
			}],
			**base_fields,
		}).insert()
		self.addCleanup(frappe.delete_doc, "Matter", matter.name, force=True)
		self.assertNotEqual(matter.owner, team_user)
		self.assertNotEqual(matter.responsible_solicitor, team_employee.name)

		open_intake = self._make_approved_intake("Team Allowance Control")
		open_customer = self._make_customer("Team Allowance Control")
		control_fields = self._matter_base_fields("Team Allowance Control")
		control_fields["responsible_solicitor"] = base_fields["responsible_solicitor"]
		unrestricted = frappe.get_doc({
			"doctype": "Matter",
			"client": open_customer.name,
			"intake": open_intake.name,
			"status": "Open",
			"is_restricted": 0,
			**control_fields,
		}).insert()
		self.addCleanup(frappe.delete_doc, "Matter", unrestricted.name, force=True)

		from case_management.case_management.doctype.matter.matter import has_permission
		self.assertTrue(has_permission(matter, user=team_user))

		frappe.set_user(team_user)
		try:
			visible = frappe.get_list(
				"Matter", filters={"name": ["in", [matter.name, unrestricted.name]]}, pluck="name"
			)
		finally:
			frappe.set_user("Administrator")

		self.assertIn(matter.name, visible)
		self.assertNotIn(unrestricted.name, visible)
		self.assertFalse(has_permission(unrestricted, user=team_user))

	def test_responsible_solicitor_can_see_their_own_restricted_matter(self):
		solicitor_user = self._make_outsider("test_responsible_solicitor@example.com")
		employee = self._make_employee_for(solicitor_user, "Responsible Solicitor Under Test")

		intake = self._make_approved_intake("Solicitor Access")
		customer = self._make_customer("Solicitor Access")
		base_fields = self._matter_base_fields("Solicitor Access")
		base_fields["responsible_solicitor"] = employee.name
		matter = frappe.get_doc({
			"doctype": "Matter",
			"client": customer.name,
			"intake": intake.name,
			"status": "Open",
			"is_restricted": 1,
			**base_fields,
		}).insert()
		self.addCleanup(frappe.delete_doc, "Matter", matter.name, force=True)
		self.assertFalse(
			frappe.db.exists("Matter Team Item", {"parent": matter.name, "employee": employee.name})
		)

		from case_management.case_management.doctype.matter.matter import (
			get_permission_query_conditions,
			has_permission,
		)
		self.assertTrue(has_permission(matter, user=solicitor_user))
		self.assertIn(
			matter.name,
			frappe.db.sql_list(
				"select name from `tabMatter` where name = %s and {0}".format(
					get_permission_query_conditions(solicitor_user)
				),
				matter.name,
			),
		)

	def test_restricted_matter_excluded_from_calendar_events(self):
		from case_management.case_management.doctype.matter.matter import get_events

		outsider = self._make_outsider("test_calendar_outsider@example.com")
		matter = self._make_matter_owned_by(outsider, "Restricted Calendar")
		start = add_days(nowdate(), -1)
		end = add_days(nowdate(), 1)

		frappe.set_user(outsider)
		try:
			before = [row.name for row in get_events(start, end)]
			self.assertIn(matter.name, before)
		finally:
			frappe.set_user("Administrator")

		matter.reload()
		matter.is_restricted = 1
		matter.save()

		frappe.set_user(outsider)
		try:
			after = [row.name for row in get_events(start, end)]
			self.assertNotIn(matter.name, after)
		finally:
			frappe.set_user("Administrator")

	def test_restricted_matter_excluded_from_matter_status_report(self):
		from case_management.case_management.report.matter_status_report.matter_status_report import execute

		outsider = self._make_outsider("test_report_outsider@example.com")
		matter = self._make_matter_owned_by(outsider, "Restricted Report")
		filters = {"opened_from": add_days(nowdate(), -1), "opened_to": add_days(nowdate(), 1)}

		frappe.set_user(outsider)
		try:
			before = [row[1] for row in execute(filters)[1]]
			self.assertIn(matter.name, before)
		finally:
			frappe.set_user("Administrator")

		matter.reload()
		matter.is_restricted = 1
		matter.save()

		frappe.set_user(outsider)
		try:
			after = [row[1] for row in execute(filters)[1]]
			self.assertNotIn(matter.name, after)
		finally:
			frappe.set_user("Administrator")

	def test_restricted_matter_excluded_from_list_for_unrelated_user(self):
		# The outsider creates the matter while it is not restricted, so they see it
		# as its owner. Administrator then restricts it: owning a matter does not get
		# anyone past an ethical wall, so it must drop out of their list.
		outsider = "test_outsider_user@example.com"
		if not frappe.db.exists("User", outsider):
			frappe.get_doc({
				"doctype": "User",
				"email": outsider,
				"first_name": "Outsider",
				"send_welcome_email": 0,
				"roles": [{"role": "Lawyer Manager"}],
			}).insert(ignore_permissions=True)
			self.addCleanup(frappe.delete_doc, "User", outsider, force=True)

		intake = self._make_approved_intake("Restricted List")
		customer = self._make_customer("Restricted List")

		frappe.set_user(outsider)
		try:
			matter = frappe.get_doc({
				"doctype": "Matter",
				"client": customer.name,
				"intake": intake.name,
				"status": "Open",
				"is_restricted": 0,
				**self._matter_base_fields("Restricted List"),
			}).insert()
		finally:
			frappe.set_user("Administrator")
		self.addCleanup(frappe.delete_doc, "Matter", matter.name, force=True)

		frappe.set_user(outsider)
		try:
			visible_before = frappe.get_list("Matter", filters={"name": matter.name}, pluck="name")
			self.assertIn(matter.name, visible_before)
		finally:
			frappe.set_user("Administrator")

		matter.reload()
		matter.is_restricted = 1
		matter.save()

		frappe.set_user(outsider)
		try:
			visible_after = frappe.get_list("Matter", filters={"name": matter.name}, pluck="name")
			self.assertNotIn(matter.name, visible_after)
		finally:
			frappe.set_user("Administrator")

		from case_management.case_management.doctype.matter.matter import has_permission
		self.assertFalse(has_permission(matter, user=outsider))
		self.assertTrue(has_permission(matter, user="Administrator"))

	def _make_user_with_role(self, email, role):
		if not frappe.db.exists("User", email):
			frappe.get_doc({
				"doctype": "User",
				"email": email,
				"first_name": role,
				"send_welcome_email": 0,
				"roles": [{"role": role}],
			}).insert(ignore_permissions=True)
			self.addCleanup(frappe.delete_doc, "User", email, force=True)
		return email

	def _make_matter(self, label, restricted=0):
		intake = self._make_approved_intake(label)
		customer = self._make_customer(label)
		matter = frappe.get_doc({
			"doctype": "Matter",
			"client": customer.name,
			"intake": intake.name,
			"status": "Open",
			"is_restricted": restricted,
			**self._matter_base_fields(label),
		}).insert()
		self.addCleanup(frappe.delete_doc, "Matter", matter.name, force=True)
		return matter

	def _visible_to(self, user, names):
		frappe.set_user(user)
		try:
			return frappe.get_list("Matter", filters={"name": ["in", names]}, pluck="name")
		finally:
			frappe.set_user("Administrator")

	def test_lawyer_sees_matter_shared_with_them_only(self):
		from frappe.share import add as share_add

		lawyer = self._make_user_with_role("test_lawyer_shared@example.com", "Lawyer")
		shared = self._make_matter("Shared With Lawyer")
		other = self._make_matter("Not Shared With Lawyer")
		share_add("Matter", shared.name, lawyer, read=1, notify=0)

		visible = self._visible_to(lawyer, [shared.name, other.name])
		self.assertIn(shared.name, visible)
		self.assertNotIn(other.name, visible)

	def test_sharing_a_restricted_matter_does_not_pass_the_wall(self):
		from frappe.share import add as share_add
		from case_management.case_management.doctype.matter.matter import has_permission

		lawyer = self._make_user_with_role("test_lawyer_wall@example.com", "Lawyer")
		walled = self._make_matter("Walled Shared", restricted=1)
		with self.assertRaises(frappe.PermissionError):
			share_add("Matter", walled.name, lawyer, read=1, notify=0)

		self.assertNotIn(walled.name, self._visible_to(lawyer, [walled.name]))
		self.assertFalse(has_permission(walled, user=lawyer))

	def test_restricting_a_matter_withdraws_existing_shares(self):
		from frappe.share import add as share_add

		lawyer = self._make_user_with_role("test_lawyer_unshare@example.com", "Lawyer")
		matter = self._make_matter("Later Walled")
		share_add("Matter", matter.name, lawyer, read=1, notify=0)
		self.assertIn(matter.name, self._visible_to(lawyer, [matter.name]))

		matter.reload()
		matter.is_restricted = 1
		matter.save()
		self.assertNotIn(matter.name, self._visible_to(lawyer, [matter.name]))

	def test_partner_sees_all_unrestricted_matters_but_not_walled_ones(self):
		partner = self._make_user_with_role("test_partner_visibility@example.com", "Partners")
		open_matter = self._make_matter("Partner Open")
		walled = self._make_matter("Partner Walled", restricted=1)

		visible = self._visible_to(partner, [open_matter.name, walled.name])
		self.assertIn(open_matter.name, visible)
		self.assertNotIn(walled.name, visible)

	def test_managing_partner_sees_walled_matters(self):
		mp = self._make_user_with_role("test_managing_partner@example.com", "Managing Partner")
		walled = self._make_matter("Managing Partner Walled", restricted=1)
		self.assertIn(walled.name, self._visible_to(mp, [walled.name]))
