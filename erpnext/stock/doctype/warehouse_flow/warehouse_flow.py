import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

ACTION_FIELDS = ("allow_receipt", "allow_transfer", "allow_issue", "allow_disposal", "allow_purchase_receipt")
INTO_STOCK = {"allow_receipt", "allow_purchase_receipt"}
NEEDS = {
	"allow_receipt": ("target_warehouse",),
	"allow_transfer": ("source_warehouse", "target_warehouse"),
	"allow_issue": ("source_warehouse",),
	"allow_disposal": ("source_warehouse",),
	"allow_purchase_receipt": (),
}


class WarehouseFlow(Document):
	def validate(self):
		if not cint(self.enabled):
			return
		chosen = [field for field in ACTION_FIELDS if cint(self.get(field))]
		if not chosen:
			frappe.throw(_("Allow at least one action at the end"))
		missing = sorted(
			{
				_(self.meta.get_label(need))
				for field in chosen
				for need in NEEDS[field]
				+ (
					("reject_warehouse",)
					if (cint(self.ask_decision) or self.inspection_template)
					and field in ("allow_transfer", *INTO_STOCK)
					else ()
				)
				if not self.get(need)
			}
		)
		if missing:
			frappe.throw(_("Fill in the warehouses the chosen actions need: {0}").format(", ".join(missing)))
		templates = [
			row.item_code
			for row in self.items
			if frappe.get_cached_value("Item", row.item_code, "has_variants")
		]
		if templates:
			frappe.throw(
				_("Templates cannot be counted, list their variants: {0}").format(", ".join(templates))
			)
		if self.piece_mode == "New Batch per Piece":
			self._check_new_pieces(chosen)
		[self._check_company(field) for field in ("source_warehouse", "target_warehouse", "reject_warehouse")]

	def _check_new_pieces(self, chosen):
		if not set(chosen) <= INTO_STOCK:
			frappe.throw(
				_(
					"New pieces are not in stock yet: they can only be received into stock or by a purchase receipt"
				)
			)
		plain = [
			row.item_code
			for row in self.items
			if not frappe.get_cached_value("Item", row.item_code, "has_batch_no")
		]
		if plain:
			frappe.throw(_("New pieces need items with batches: {0}").format(", ".join(plain)))

	def _check_company(self, field):
		warehouse = self.get(field)
		if warehouse and frappe.db.get_value("Warehouse", warehouse, "company") != self.company:
			frappe.throw(_("Warehouse {0} belongs to another company").format(warehouse))
