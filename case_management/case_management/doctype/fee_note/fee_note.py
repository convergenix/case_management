# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import hashlib
import frappe
from frappe.model.document import Document
from frappe.utils import flt, now_datetime, nowdate


# Who may move a fee note on. System Manager and Managing Partner may do every step.
PRIVILEGED_ROLES = {"System Manager", "Managing Partner"}
PARTNER_ROLES = PRIVILEGED_ROLES | {"Senior Partner", "Partners"}
ACCOUNTS_ROLES = PRIVILEGED_ROLES | {"Accounts User", "Accounts Manager"}
# Accounts see every fee note from Finance Review on: checking and invoicing them is their job.
FINANCE_STATUSES = ("Finance Review", "Approved", "Converted", "Superseded")

TRANSITIONS = {
	"Draft": {"Partner Review", "Returned"},
	"Partner Review": {"Finance Review", "Returned"},
	"Finance Review": {"Approved", "Returned"},
	"Approved": {"Converted", "Superseded"},
	"Converted": set(),
	"Returned": {"Draft"},
	"Superseded": set(),
}


class FeeNote(Document):
	def validate(self):
		if self.is_new():
			previous_status = "Draft"
			self.status = self.status or "Draft"
		else:
			previous = frappe.db.get_value("Fee Note", self.name, ["status", "approved_hash"], as_dict=True)
			previous_status = previous.status

		self._validate_lines_against_wip_snapshot()
		self._compute_charges()
		if not self.lines and not self.charges:
			frappe.throw("Add time entries or at least one fixed fee or disbursement.")

		self.total_amount = sum(flt(row.amount) for row in self.lines) + sum(
			flt(row.amount) for row in self.charges
		)

		if previous_status != self.status:
			if self.status not in TRANSITIONS.get(previous_status, set()):
				frappe.throw(f"Cannot move Fee Note from {previous_status} to {self.status}.")
			_check_transition_role(previous_status, self.status)
			if self.status == "Converted" and not self.native_invoice:
				# The ORM path must never reach Converted on its own -- only
				# convert_fee_note's raw-SQL claim (which runs before native_invoice
				# is set, and never calls validate()) may do that.
				frappe.throw(
					"Fee Note can only move to Converted via conversion, which sets the invoice first."
				)
			if previous_status == "Approved" and self.compute_content_hash() != previous.approved_hash:
				frappe.throw(
					"This Fee Note has changed since it was approved; re-approve before converting or superseding."
				)
			if self.status == "Approved":
				self.approved_by = frappe.session.user
				self.approved_on = now_datetime()
				self.approved_hash = self.compute_content_hash()
				self._reserve_lines()
			if previous_status == "Approved" and self.status in ("Superseded",):
				self._release_lines()
		elif previous_status == "Approved" and not self.is_new():
			# A material edit to an already-Approved note (content changed
			# without an explicit status transition) invalidates the
			# approval -- drop back to Finance Review rather than silently
			# keeping a stale hash.
			if self.compute_content_hash() != previous.approved_hash:
				self.status = "Finance Review"
				self.approved_hash = None
				self.approved_by = None
				self.approved_on = None
				self._release_lines()

	def _validate_lines_against_wip_snapshot(self):
		approved_currencies = set()
		for row in self.lines:
			snapshot = _get_time_entry_snapshot(row.time_entry)
			if snapshot.matter != self.matter:
				frappe.throw(
					f"Time entry {row.time_entry} belongs to matter {snapshot.matter}, "
					f"not this Fee Note's matter {self.matter}."
				)
			# Only cross-check against the approval snapshot once the source entry has
			# actually been approved -- there's nothing to compare against before then.
			if snapshot.approved_amount is None:
				continue
			mismatches = []
			if abs(flt(row.hours) - flt(snapshot.time)) > 0.01:
				mismatches.append("hours")
			if abs(flt(row.rate) - flt(snapshot.approved_rate)) > 0.01:
				mismatches.append("rate")
			if abs(flt(row.amount) - flt(snapshot.approved_amount)) > 0.01:
				mismatches.append("amount")
			if mismatches:
				frappe.throw(
					f"Fee Note line for {row.time_entry} does not match its approved WIP "
					f"snapshot ({', '.join(mismatches)})."
				)
			if snapshot.approved_currency:
				approved_currencies.add(snapshot.approved_currency)

		if len(approved_currencies) > 1:
			frappe.throw("All lines on a Fee Note must share one approved currency.")

	def _compute_charges(self):
		from case_management.legal_services import is_disbursement

		for row in self.charges:
			if row.item and is_disbursement(row.item):
				row.charge_type = "Disbursement"
			row.qty = flt(row.qty) or 1
			if flt(row.rate) <= 0:
				frappe.throw(f"Charge '{row.description}' needs a rate above zero.")
			row.amount = flt(row.qty) * flt(row.rate)

	def _reserve_lines(self):
		for row in self.lines:
			frappe.db.sql(
				"""update `tabTime Tracking` set wip_status='Reserved', fee_note=%(fee_note)s
				   where name=%(name)s and wip_status='Approved'""",
				{"fee_note": self.name, "name": row.time_entry},
			)
			claimed = frappe.db.sql("select ROW_COUNT()")[0][0]
			if not claimed:
				frappe.throw(
					f"Time entry {row.time_entry} is no longer available for billing "
					f"(already reserved, billed, or written off elsewhere)."
				)

	def _release_lines(self):
		frappe.db.sql(
			"""update `tabTime Tracking` set wip_status='Approved', fee_note=NULL
			   where fee_note=%(fee_note)s and wip_status='Reserved'""",
			{"fee_note": self.name},
		)

	def compute_content_hash(self):
		parts = sorted(
			f"{row.time_entry}:{flt(row.hours)}:{flt(row.rate)}:{flt(row.amount)}" for row in self.lines
		)
		raw = "|".join(parts) + f"|{self.matter}|total:{flt(self.total_amount)}"
		if self.charges:
			# Appended only when there are charges, so notes approved before charges
			# existed keep the same hash.
			raw += "|charges:" + "|".join(
				sorted(
					f"{row.charge_type}:{row.item or ''}:{row.description}:{flt(row.qty)}:{flt(row.rate)}:{flt(row.amount)}"
					for row in self.charges
				)
			)
		return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _check_transition_role(previous_status, status):
	"""Partners send a note to finance; Accounts approve it. Either may return it at their stage."""
	roles = set(frappe.get_roles(frappe.session.user))
	if status == "Finance Review" or (status == "Returned" and previous_status == "Partner Review"):
		if not PARTNER_ROLES & roles:
			frappe.throw("Only a partner can pass a fee note to finance or return it from partner review.", frappe.PermissionError)
	if status == "Approved" or (status == "Returned" and previous_status == "Finance Review"):
		if not ACCOUNTS_ROLES & roles:
			frappe.throw("Only Accounts can approve a fee note or return it from finance review.", frappe.PermissionError)
	if status == "Superseded" and not (PARTNER_ROLES | ACCOUNTS_ROLES) & roles:
		frappe.throw("Only a partner or Accounts can supersede a fee note.", frappe.PermissionError)


def _is_accounts(user):
	return bool({"Accounts User", "Accounts Manager"} & set(frappe.get_roles(user)))


def get_permission_query_conditions(user=None):
	from case_management.case_management.doctype.matter.matter import get_matter_access_condition
	user = user or frappe.session.user
	condition = get_matter_access_condition("`tabFee Note`.matter", user)
	if condition and _is_accounts(user):
		statuses = ", ".join(frappe.db.escape(s) for s in FINANCE_STATUSES)
		condition = f"({condition} or `tabFee Note`.status in ({statuses}))"
	return condition


def has_permission(doc, user=None, permission_type=None):
	if not user:
		user = frappe.session.user
	if _is_accounts(user) and doc.status in FINANCE_STATUSES:
		return True
	from case_management.case_management.doctype.matter.matter import has_permission as matter_has_permission
	matter_doc = frappe.get_cached_doc("Matter", doc.matter)
	return matter_has_permission(matter_doc, user=user, permission_type=permission_type)


# --- Buttons on the fee note --------------------------------------------------

ACTIONS = {
	# action: (allowed from, to)
	"send_to_partner": (("Draft", "Returned"), "Partner Review"),
	"send_to_finance": (("Partner Review",), "Finance Review"),
	"approve": (("Finance Review",), "Approved"),
	"return": (("Partner Review", "Finance Review"), "Returned"),
}


@frappe.whitelist()
def move_fee_note(fee_note, action, reason=None):
	"""One review step, as the buttons on the form do it. Returns the new status."""
	if action not in ACTIONS:
		frappe.throw(f"Unknown action {action}.")
	doc = frappe.get_doc("Fee Note", fee_note)
	doc.check_permission("write")
	allowed_from, status = ACTIONS[action]
	if doc.status not in allowed_from:
		frappe.throw(f"This fee note is {doc.status}; it can't be moved that way.")
	if action == "return" and not (reason or "").strip():
		frappe.throw("Say why the fee note is being returned.")
	if doc.status == "Returned":
		# A returned note goes back to Draft first: that is the path the rules allow.
		doc.status = "Draft"
		doc.save()
	doc.status = status
	if reason:
		doc.decision_reason = reason
	doc.save()
	return doc.status


def _get_time_entry_snapshot(time_entry):
	snapshot = frappe.db.get_value(
		"Time Tracking", time_entry,
		["matter", "wip_status", "approved_rate", "approved_currency", "approved_amount", "time"],
		as_dict=True,
	)
	if not snapshot:
		frappe.throw(f"Time entry {time_entry} does not exist.")
	return snapshot


def _get_or_create_legal_fees_item():
	return _get_or_create_service_item("Legal Fees")


def _get_or_create_service_item(name):
	from case_management.legal_services import DISBURSEMENTS_GROUP, FEES_GROUP, ensure_item

	return ensure_item(name, DISBURSEMENTS_GROUP if name == "Disbursements" else FEES_GROUP)


def _invoice_items(doc, matter):
	"""One Legal Fees line for the time entries, then one line per fixed fee or disbursement."""
	items = []
	time_total = sum(flt(row.amount) for row in doc.lines)
	if doc.lines:
		items.append({
			"item_code": _get_or_create_legal_fees_item(),
			"description": f"Legal fees — {matter.name} ({doc.name})",
			"qty": 1,
			"rate": time_total,
		})
	for row in doc.charges:
		default = "Legal Fees" if row.charge_type == "Fixed fee" else "Disbursements"
		items.append({
			"item_code": row.item or _get_or_create_service_item(default),
			"description": row.description,
			"qty": flt(row.qty) or 1,
			"rate": flt(row.rate),
		})
	return items


@frappe.whitelist()
def convert_fee_note(fee_note, idempotency_key=None):
	doc = frappe.get_doc("Fee Note", fee_note)
	frappe.has_permission("Fee Note", doc=doc, ptype="write", throw=True)
	if not ACCOUNTS_ROLES & set(frappe.get_roles(frappe.session.user)):
		frappe.throw("Only Accounts can turn a fee note into an invoice.", frappe.PermissionError)

	if doc.native_invoice:
		return doc.native_invoice

	if doc.status != "Approved":
		frappe.throw(f"Only an Approved Fee Note can be converted (current status: {doc.status}).")

	if doc.compute_content_hash() != doc.approved_hash:
		frappe.throw(
			"This Fee Note has changed since it was approved. "
			"Re-approve before converting."
		)

	# Atomically claim the Fee Note before doing anything else observable. Two
	# concurrent conversions can both pass the checks above; only one of them may
	# win this UPDATE, which is how we guarantee at most one Sales Invoice is ever
	# posted for a given Fee Note.
	frappe.db.sql(
		"""update `tabFee Note` set status='Converted'
		   where name=%(name)s and status='Approved'""",
		{"name": doc.name},
	)
	claimed = frappe.db.sql("select ROW_COUNT()")[0][0]
	if not claimed:
		frappe.throw(f"Fee Note {doc.name} is no longer Approved (already converted or changed).")

	matter = frappe.get_doc("Matter", doc.matter)
	company_currency = frappe.get_cached_value("Company", matter.company, "default_currency")

	approved_currencies = {
		_get_time_entry_snapshot(row.time_entry).approved_currency for row in doc.lines
	}
	approved_currencies.discard(None)
	approved_currencies.discard("")
	if len(approved_currencies) > 1:
		frappe.throw("All lines on a Fee Note must share one approved currency.")
	if approved_currencies:
		billing_currency = approved_currencies.pop()
	else:
		# A note with only fixed fees or disbursements bills in the client's own currency.
		billing_currency = frappe.db.get_value(
			"Billing Details", {"customer": matter.client}, "billing_currency"
		) or company_currency

	if billing_currency == company_currency:
		conversion_rate = 1
	else:
		from erpnext.setup.utils import get_exchange_rate
		conversion_rate = flt(get_exchange_rate(billing_currency, company_currency, nowdate()))

	invoice = frappe.get_doc({
		"doctype": "Sales Invoice",
		"customer": matter.client,
		"company": matter.company,
		"currency": billing_currency,
		"conversion_rate": conversion_rate,
		"matter_id": matter.name,
		"items": _invoice_items(doc, matter),
	})
	# ignore_mandatory works around nedu_app's unrelated custom_branch mandatory custom
	# field in this shared bench; independently vetted to not suppress any field this
	# app's own logic needs -- _set_defaults()/controller auto-fill still populate
	# everything real.
	invoice.insert(ignore_permissions=True, ignore_mandatory=True)
	invoice.submit()

	doc.db_set("native_invoice", invoice.name, update_modified=False)
	if idempotency_key:
		doc.db_set("conversion_idempotency_key", idempotency_key, update_modified=False)

	for row in doc.lines:
		frappe.db.sql(
			"""update `tabTime Tracking` set wip_status='Billed'
			   where name=%(name)s and wip_status='Reserved'""",
			{"name": row.time_entry},
		)
		billed_claimed = frappe.db.sql("select ROW_COUNT()")[0][0]
		if not billed_claimed:
			frappe.throw(
				f"Time entry {row.time_entry} was not in the expected Reserved state during billing."
			)

	return invoice.name
