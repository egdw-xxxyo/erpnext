import frappe

from erpnext.manufacturing.flow.engine import serial_at_stage


class SerialAtStageWorkOrder:
	def create_serial_no_batch_no(self):
		if serial_at_stage(self.get("production_line")):
			return
		super().create_serial_no_batch_no()

	def create_job_card(self):
		if serial_at_stage(self.get("production_line")):
			return
		super().create_job_card()


class SerialAtStageStockEntry:
	def check_if_operations_completed(self):
		if serial_at_stage(frappe.db.get_value("Work Order", self.work_order, "production_line")):
			return
		super().check_if_operations_completed()
