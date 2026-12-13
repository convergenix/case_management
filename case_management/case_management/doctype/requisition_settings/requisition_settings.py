import frappe
from frappe.model.document import Document
from frappe.utils import flt


class RequisitionSettings(Document):
	def validate(self):
		open_ended = [row for row in self.approval_limits if not flt(row.up_to_amount)]
		if len(open_ended) > 1:
			frappe.throw("Only one row can have no upper amount.")
		self.approval_limits.sort(key=lambda row: flt(row.up_to_amount) or float("inf"))
		for i, row in enumerate(self.approval_limits, 1):
			row.idx = i
