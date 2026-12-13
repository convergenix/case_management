import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt, nowdate

from case_management.case_management.doctype.fee_note.fee_note import convert_fee_note
from case_management.case_management.doctype.fee_note import test_fee_note_conversion as conversion_tests
from case_management.legal_services import (
	DISBURSEMENTS_GROUP,
	FEES_GROUP,
	ROOT_GROUP,
	ensure_catalogue,
	get_service_defaults,
	is_disbursement,
)


class TestFeeNoteCharges(FrappeTestCase):
	# Borrow the matter and approved-fee-note builders without re-running that module's tests.
	setUp = conversion_tests.TestFeeNoteConversion.setUp
	_ensure_currency_exchange = conversion_tests.TestFeeNoteConversion._ensure_currency_exchange
	_make_matter_with_approved_fee_note = conversion_tests.TestFeeNoteConversion._make_matter_with_approved_fee_note

	def _approve(self, fee_note):
		steps = ["Draft", "Partner Review", "Finance Review", "Approved"]
		for status in steps[steps.index(fee_note.status) + 1 :]:
			fee_note.status = status
			fee_note.save()
		fee_note.reload()

	def test_catalogue_creates_legal_services_groups_and_items(self):
		ensure_catalogue()
		self.assertEqual(frappe.db.get_value("Item Group", FEES_GROUP, "parent_item_group"), ROOT_GROUP)
		self.assertEqual(frappe.db.get_value("Item Group", DISBURSEMENTS_GROUP, "parent_item_group"), ROOT_GROUP)
		self.assertTrue(frappe.db.exists("Item", "Consultation"))
		self.assertTrue(is_disbursement("Stamp Duty"))
		self.assertFalse(is_disbursement("Consultation"))
		defaults = get_service_defaults("Court Filing Fees")
		self.assertEqual(defaults["charge_type"], "Disbursement")
		# Running it again changes nothing.
		ensure_catalogue()

	def test_fee_note_with_only_charges_converts_to_one_invoice_line_per_charge(self):
		ensure_catalogue()
		first, _entry = self._make_matter_with_approved_fee_note(label=f"Charges {frappe.generate_hash(length=6)}")
		fee_note = frappe.get_doc({
			"doctype": "Fee Note", "matter": first.matter, "cutoff_date": nowdate(),
			"charges": [
				{"charge_type": "Fixed fee", "item": "Company Formation", "description": "Incorporation", "rate": 250000},
				{"item": "Stamp Duty", "description": "Stamp duty on deed", "qty": 2, "rate": 15000},
			],
		}).insert()
		self.addCleanup(frappe.delete_doc, "Fee Note", fee_note.name, force=True)
		self.assertEqual(flt(fee_note.total_amount), 280000)
		# The Stamp Duty row follows its item's group even though it was left as the default type.
		self.assertEqual(fee_note.charges[1].charge_type, "Disbursement")

		self._approve(fee_note)
		invoice_name = convert_fee_note(fee_note.name, idempotency_key=f"charges-{fee_note.name}")
		self.addCleanup(conversion_tests._cancel_and_delete_invoice, invoice_name)
		invoice = frappe.get_doc("Sales Invoice", invoice_name)
		self.assertEqual([i.item_code for i in invoice.items], ["Company Formation", "Stamp Duty"])
		self.assertEqual(flt(invoice.grand_total), 280000)

	def test_adding_a_disbursement_after_approval_needs_reapproval_and_bills_with_time(self):
		ensure_catalogue()
		fee_note, entry = self._make_matter_with_approved_fee_note(label=f"Mixed {frappe.generate_hash(length=6)}")
		time_total = flt(fee_note.total_amount)

		fee_note.append("charges", {"charge_type": "Disbursement", "description": "Courier", "rate": 5000})
		fee_note.save()
		self.assertEqual(fee_note.status, "Finance Review")
		self.assertFalse(fee_note.approved_hash)
		self.assertEqual(flt(fee_note.total_amount), time_total + 5000)

		self._approve(fee_note)
		invoice_name = convert_fee_note(fee_note.name, idempotency_key=f"mixed-{fee_note.name}")
		self.addCleanup(conversion_tests._cancel_and_delete_invoice, invoice_name)
		invoice = frappe.get_doc("Sales Invoice", invoice_name)
		self.assertEqual([i.item_code for i in invoice.items], ["Legal Fees", "Disbursements"])
		self.assertEqual(flt(invoice.grand_total), time_total + 5000)
		entry.reload()
		self.assertEqual(entry.wip_status, "Billed")

	def test_empty_fee_note_and_zero_rate_charge_are_refused(self):
		first, _entry = self._make_matter_with_approved_fee_note(label=f"Empty {frappe.generate_hash(length=6)}")
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Fee Note", "matter": first.matter, "cutoff_date": nowdate()}).insert()
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({
				"doctype": "Fee Note", "matter": first.matter, "cutoff_date": nowdate(),
				"charges": [{"description": "Nothing", "rate": 0}],
			}).insert()
