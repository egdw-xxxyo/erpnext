"""Money spent on tasks, in company currency.

Sources: submitted Purchase Invoices, Payment Requests that do not pay one of those invoices
(advances, direct payments — an invoice and its request are never counted twice), Timesheet
costing, Expense Claims, material issued from stock with the task set and the salary of the time
people logged on billable tasks (see `salary_cost`).
"""

import frappe
from frappe.utils import flt

from erpnext.projects.board import expected as expected_cost
from erpnext.projects.board import salary_cost
from erpnext.projects.task_payments import _request_company_amount


def ledger(tasks, expected=False):
	tasks = list(dict.fromkeys(t for t in tasks or [] if t))
	if not tasks:
		return []
	rows = []
	invoices = set()

	for pi in frappe.get_all(
		"Purchase Invoice",
		filters={"custom_task": ["in", tasks], "docstatus": 1},
		fields=["name", "custom_task", "posting_date", "base_grand_total", "status", "supplier_name"],
	):
		invoices.add(pi.name)
		rows.append(
			_row(
				pi.custom_task,
				"Purchase Invoice",
				pi.name,
				pi.posting_date,
				pi.base_grand_total,
				pi.status,
				pi.supplier_name,
			)
		)

	for pr in frappe.get_all(
		"Payment Request",
		filters={"custom_task": ["in", tasks], "docstatus": 1},
		fields=[
			"name",
			"custom_task",
			"transaction_date",
			"grand_total",
			"status",
			"reference_doctype",
			"reference_name",
			"custom_short_description",
			"party_name",
		],
	):
		if pr.reference_doctype == "Purchase Invoice" and pr.reference_name in invoices:
			continue
		rows.append(
			_row(
				pr.custom_task,
				"Payment Request",
				pr.name,
				pr.transaction_date,
				_request_company_amount(pr),
				pr.status,
				pr.custom_short_description or pr.party_name,
			)
		)

	for ts in frappe.db.sql(
		"""
		select td.parent as name, td.task, min(date(td.from_time)) as date,
			sum(td.costing_amount) as amount, sum(td.hours) as hours, ts.status, ts.employee_name
		from `tabTimesheet Detail` td
		join `tabTimesheet` ts on ts.name = td.parent
		where td.task in %(tasks)s and ts.docstatus = 1
		group by td.parent, td.task, ts.status, ts.employee_name
		""",
		{"tasks": tuple(tasks)},
		as_dict=True,
	):
		row = _row(ts.task, "Timesheet", ts.name, ts.date, ts.amount, ts.status, ts.employee_name)
		row["hours"] = flt(ts.hours, 2)
		rows.append(row)

	if frappe.db.exists("DocType", "Expense Claim") and frappe.db.has_column("Expense Claim", "task"):
		for ec in frappe.get_all(
			"Expense Claim",
			filters={"task": ["in", tasks], "docstatus": 1},
			fields=["name", "task", "posting_date", "total_sanctioned_amount", "status", "employee_name"],
		):
			rows.append(
				_row(
					ec.task,
					"Expense Claim",
					ec.name,
					ec.posting_date,
					ec.total_sanctioned_amount,
					ec.status,
					ec.employee_name,
				)
			)

	if frappe.db.has_column("Stock Entry", "custom_task"):
		for se in frappe.db.sql(
			"""
			select se.name, se.custom_task as task, se.posting_date as date, se.stock_entry_type,
				sum(sed.basic_amount) as amount
			from `tabStock Entry` se
			join `tabStock Entry Detail` sed on sed.parent = se.name
			where se.custom_task in %(tasks)s and se.docstatus = 1
				and ifnull(sed.s_warehouse, '') != '' and ifnull(sed.t_warehouse, '') = ''
			group by se.name, se.custom_task, se.posting_date, se.stock_entry_type
			""",
			{"tasks": tuple(tasks)},
			as_dict=True,
		):
			rows.append(_row(se.task, "Stock Entry", se.name, se.date, se.amount, se.stock_entry_type, None))

	if frappe.db.table_exists("Task Expense"):
		for ex in frappe.get_all(
			"Task Expense",
			filters={
				"parent": ["in", tasks],
				"parenttype": "Task",
				"parentfield": "custom_expenses",
				"planned": 0,
			},
			fields=[
				"name",
				"parent",
				"kind",
				"item_code",
				"description",
				"qty",
				"uom",
				"rate",
				"amount",
				"added_on",
			],
		):
			row = _row(
				ex.parent,
				"Task Expense",
				ex.name,
				ex.added_on.date() if ex.added_on else None,
				ex.amount,
				ex.kind,
				_expense_title(ex),
			)
			row["item_code"] = ex.item_code
			rows.append(row)

	rows.extend(salary_cost.rows(tasks))
	if expected:
		rows.extend(_planned_expenses(tasks))
		rows.extend(expected_cost.rows(tasks))

	rows.sort(key=lambda r: (str(r["date"] or ""), r["name"] or ""), reverse=True)
	return rows


def _planned_expenses(tasks):
	"""Estimates added while the task was New: shown next to the actual spending, never summed in it."""
	out = []
	if not frappe.db.table_exists("Task Expense"):
		return out
	for ex in frappe.get_all(
		"Task Expense",
		filters={
			"parent": ["in", tasks],
			"parenttype": "Task",
			"parentfield": "custom_expenses",
			"planned": 1,
		},
		fields=[
			"name",
			"parent",
			"kind",
			"item_code",
			"description",
			"qty",
			"uom",
			"rate",
			"amount",
			"added_on",
		],
	):
		row = _row(
			ex.parent,
			"Task Expense",
			ex.name,
			ex.added_on.date() if ex.added_on else None,
			ex.amount,
			ex.kind,
			_expense_title(ex),
		)
		row.update({"item_code": ex.item_code, "expected": 1})
		out.append(row)
	return out


def _expense_title(ex):
	qty = f"{flt(ex.qty):g}"
	unit = f" {ex.uom}" if ex.uom else ""
	return f"{ex.description} · {qty}{unit} × {flt(ex.rate, 2):g}"


def personal(tasks):
	"""Only the expenses the current user logged on the tasks: all they see without the PIN."""
	tasks = list(dict.fromkeys(t for t in tasks or [] if t))
	if not tasks or not frappe.db.table_exists("Task Expense"):
		return []
	rows = []
	for ex in frappe.get_all(
		"Task Expense",
		filters={
			"parent": ["in", tasks],
			"parenttype": "Task",
			"parentfield": "custom_expenses",
			"added_by": frappe.session.user,
		},
		fields=[
			"name",
			"parent",
			"kind",
			"item_code",
			"description",
			"qty",
			"uom",
			"rate",
			"amount",
			"added_on",
			"planned",
		],
	):
		row = _row(
			ex.parent,
			"Task Expense",
			ex.name,
			ex.added_on.date() if ex.added_on else None,
			ex.amount,
			ex.kind,
			_expense_title(ex),
		)
		row["item_code"] = ex.item_code
		if ex.planned:
			row["expected"] = 1
		rows.append(row)
	rows.sort(key=lambda r: (str(r["date"] or ""), r["name"] or ""), reverse=True)
	return rows


def totals(tasks):
	result = {}
	for row in ledger(tasks):
		result[row["task"]] = result.get(row["task"], 0) + row["amount"]
	return result


def mask(rows):
	"""Keep amounts, hide document names of doctypes the user cannot read."""
	readable = {}
	for row in rows:
		doctype = row["doctype"]
		if doctype in ("Task Expense", "Task Work Log"):
			continue
		if doctype not in readable:
			readable[doctype] = bool(frappe.has_permission(doctype, "read"))
		if not readable[doctype]:
			row["name"] = None
			row["title"] = None
	return rows


def _row(task, doctype, name, date, amount, status, title):
	return {
		"task": task,
		"doctype": doctype,
		"name": name,
		"date": str(date) if date else None,
		"amount": flt(amount, 2),
		"status": status,
		"title": title,
	}
