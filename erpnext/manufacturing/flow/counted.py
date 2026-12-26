import frappe
from frappe import _
from frappe.query_builder.functions import Sum
from frappe.utils import add_days, cint, flt, now_datetime

from erpnext.manufacturing.flow import actions, requirements, routes, stock

RECORD = "CMD-PU-COUNT"
UNDO = "CMD-PU-COUNT-UNDO"
COMMANDS = {
	RECORD: ("Записати зроблене", "Етап виробу: скільки деталей без номера зроблено"),
	UNDO: ("Скасувати останній запис", "Етап виробу: скасувати останній запис кількості деталей"),
}
OPERATION = "count_operation"
QTY = "count_qty"
REJECTED = "count_rejected"
FIELDS = (QTY, REJECTED)
WARN = "Warn"
FAILED = "Scrapped"


def _totals(order, operation, lock=False):
	table = frappe.qb.DocType("Production Count")
	query = (
		frappe.qb.from_(table)
		.select(Sum(table.qty), Sum(table.rejected_qty))
		.where((table.work_order == order) & (table.operation == operation) & (table.cancelled == 0))
	)
	good, rejected = (query.for_update() if lock else query).run()[0]
	return frappe._dict(good=cint(good), rejected=cint(rejected))


def _passed_units(order, operation, status=None, lock=False):
	stage = frappe.qb.DocType("Production Unit Stage")
	unit = frappe.qb.DocType("Production Unit")
	query = (
		frappe.qb.from_(stage)
		.join(unit)
		.on(unit.name == stage.parent)
		.select(stage.parent)
		.where((unit.work_order == order) & (stage.operation == operation) & (stage.result == "Passed"))
	)
	query = query.where(unit.status == status) if status else query
	return len(set((query.for_update() if lock else query).run()))


def _target(route, branch):
	return next(row for row in routes.route_doc(route).stages if row.operation == branch.merge_operation)


def per(route, branch, bom):
	target = _target(route, branch)
	base = routes.pieces(bom, target.operation) if routes.counted_branch(route, target) else 1
	own = routes.path(route, branch.branch_name, bom)
	return max(routes.pieces(bom, own[-1].operation) // base, 1) if own else 1


def _branch_problems(route, branch, bom):
	own = routes.path(route, branch.branch_name, bom)
	found = {row.operation: routes.pieces(bom, row.operation) for row in own}
	if len(set(found.values())) > 1:
		return [
			_("Branch {0}: every operation needs the same number of parts per item, the BOM has {1}").format(
				branch.branch_name, ", ".join(f"{operation}: {qty}" for operation, qty in found.items())
			)
		]
	target = _target(route, branch)
	if not own or not routes.counted_branch(route, target):
		return []
	mine, base = routes.pieces(bom, own[-1].operation), routes.pieces(bom, target.operation)
	if mine % base:
		return [
			_("Branch {0}: {1} parts per item do not divide evenly between {2} parts of stage {3}").format(
				branch.branch_name, mine, base, target.stage_name
			)
		]
	return []


def problems(route, bom):
	return [
		*(text for branch in routes.counted_branches(route) for text in _branch_problems(route, branch, bom)),
		*(
			_(
				"Stage {0}: the BOM has {1} parts per item, this works only on a branch of parts without numbers"
			).format(row.stage_name, routes.pieces(bom, row.operation))
			for row in routes.route_doc(route).stages
			if routes.pieces(bom, row.operation) > 1 and not routes.counted_branch(route, row)
		),
	]


def in_use(route=None, bom=None):
	orders = frappe.get_all(
		"Production Count",
		filters={"cancelled": 0, **({"route": route} if route else {})},
		pluck="work_order",
		distinct=True,
	)
	return bool(
		orders
		and frappe.db.exists(
			"Work Order",
			{
				"name": ("in", orders),
				"status": ("in", ("Not Started", "In Process")),
				**({"bom_no": bom} if bom else {}),
			},
		)
	)


def _taken(order, route, branch, bom, lock=False):
	target = _target(route, branch)
	if not routes.counted_branch(route, target):
		return _passed_units(order, target.operation, lock=lock) * per(route, branch, bom)
	used = _totals(order, target.operation, lock)
	return (used.good + used.rejected) * per(route, branch, bom)


def _source(order, branch, last, taken, per, lock):
	return frappe._dict(
		branch=branch.branch_name,
		stage_name=last.stage_name,
		per=per,
		ready=_totals(order, last.operation, lock).good - taken,
		stops=branch.when_short != WARN,
	)


def _joining_sources(order, route, stage, bom, lock=False):
	return [
		_source(
			order,
			branch,
			routes.path(route, branch.branch_name, bom)[-1],
			_taken(order, route, branch, bom, lock),
			per(route, branch, bom),
			lock,
		)
		for branch in routes.counted_joining(route, stage.operation, bom)
	]


def _previous(route, stage, bom):
	return next(
		(row for row in reversed(routes.path(route, stage.branch, bom)) if row.idx < stage.idx),
		None,
	)


def sources(order, route, stage, bom, lock=False):
	joining = _joining_sources(order, route, stage, bom, lock)
	branch = routes.counted_branch(route, stage)
	previous = branch and _previous(route, stage, bom)
	if not previous:
		return joining
	used = _totals(order, stage.operation, lock)
	return [_source(order, branch, previous, used.good + used.rejected, 1, lock), *joining]


def needed(order, qty, route, stage, bom):
	branch = routes.counted_branch(route, stage)
	if not branch:
		return cint(qty) + _passed_units(order, stage.operation, FAILED)
	upcoming = next((row for row in routes.path(route, stage.branch, bom) if row.idx > stage.idx), None)
	target = upcoming or _target(route, branch)
	lost = _totals(order, target.operation).rejected if routes.counted_branch(route, target) else 0
	return (needed(order, qty, route, target, bom) + lost) * (1 if upcoming else per(route, branch, bom))


def _short_text(source, need):
	return _("{0}: need {1} pcs, ready {2}").format(source.branch, need, source.ready)


def _check_sources(found, times):
	short = [(row, row.per * times) for row in found if row.ready < row.per * times]
	stopping = [_short_text(row, need) for row, need in short if row.stops]
	if stopping:
		frappe.throw(_("Not enough ready parts. {0}").format("; ".join(stopping)))
	return [_("Not enough ready parts. {0}").format(_short_text(row, need)) for row, need in short]


def _lock(order):
	frappe.db.get_value("Work Order", order, "name", for_update=True)


def _already_took(unit, stage):
	return any(row.operation == stage.operation and row.result == "Passed" for row in unit.stages)


def waiting(unit, stage):
	if _already_took(unit, stage):
		return []
	return _joining_sources(unit.work_order, unit.route, stage, routes.unit_bom(unit))


def short(unit, stage):
	return [_short_text(row, row.per) for row in waiting(unit, stage) if row.stops and row.ready < row.per]


def check_ready(unit, stage):
	bom = routes.unit_bom(unit)
	if not routes.counted_joining(unit.route, stage.operation, bom) or _already_took(unit, stage):
		return []
	_lock(unit.work_order)
	return _check_sources(_joining_sources(unit.work_order, unit.route, stage, bom, lock=True), 1)


def _served_operations(workplace):
	return [
		(route, stage)
		for route in frappe.get_all("Process Route", filters={"status": "Active"}, pluck="name")
		for stage in routes.served_stages(route, workplace)
		if routes.counted_branch(route, stage)
	]


def operations():
	return list(
		dict.fromkeys(
			stage.operation
			for route in frappe.get_all("Process Route", filters={"status": "Active"}, pluck="name")
			for stage in routes.route_doc(route).stages
			if routes.counted_branch(route, stage)
		)
	)


def _job(order, route, stage):
	totals = _totals(order.name, stage.operation)
	found = sources(order.name, route, stage, order.bom_no)
	need = needed(order.name, order.qty, route, stage, order.bom_no)
	return frappe._dict(
		order=order,
		route=route,
		stage=stage,
		good=totals.good,
		rejected=totals.rejected,
		needed=need,
		left=max(need - totals.good, 0),
		sources=found,
		can=min((max(row.ready, 0) // row.per for row in found if row.stops), default=None),
	)


def jobs(workplace):
	from erpnext.manufacturing.flow import active_order, engine

	served = _served_operations(workplace) if workplace else []
	if not served:
		return []
	return [
		_job(order, route, stage)
		for order in active_order._running()
		if engine.serial_at_stage(order.production_line)
		for found in [routes.find_route(order.bom_no)]
		for route, stage in served
		if route == found and stage.operation in routes.bom_operations(order.bom_no)
	]


def _pick(found, order=None, operation=None):
	fitting = [
		job
		for job in found
		if (not order or job.order.name == order) and (not operation or job.stage.operation == operation)
	]
	return next(
		(
			job
			for fits in (lambda job: job.left and job.can != 0, lambda job: job.left, lambda job: True)
			for job in fitting
			if fits(job)
		),
		None,
	)


def chosen(workplace, context):
	found = jobs(workplace)
	order = context.get("work_order")
	return found, _pick(found, order, context.get(OPERATION)) or _pick(found, order)


def _whole(value, label):
	number = flt(value)
	if number < 0 or number % 1:
		frappe.throw(_("{0}: enter a whole number, zero or more").format(label))
	return cint(number)


def _spent(job):
	bom = job.order.bom_no
	own = [row for row in routes.path(job.route, job.stage.branch, bom) if row.idx <= job.stage.idx]
	return {found.idx for row in own for found in [*routes.carried(job.route, row, bom), row]}


def _write_off(job, rejected, company):
	stages = _spent(job)
	pieces = routes.pieces(job.order.bom_no, job.stage.operation)
	order = frappe._dict(work_order=job.order.name)
	rows = [
		{
			"item_code": row.item_code,
			"qty": flt(row.qty * rejected / pieces, 6),
			"s_warehouse": requirements.needed_warehouse(order, row.item_code),
		}
		for row in requirements.layout(job.route, requirements.bom_items(job.order.bom_no))
		if row.stage_no in stages
	]
	if not rows or not rejected:
		return None
	return stock._submit(
		stock._entry(
			"Material Issue",
			company,
			rows,
			_("Work Order {0}, stage {1}: {2} pcs rejected").format(
				job.order.name, job.stage.stage_name, rejected
			),
		)
	)


def _atomic(action):
	from erpnext.manufacturing.flow import engine

	return engine.atomic(action)()


def _checklist(job, workplace):
	from erpnext.manufacturing.flow import post_checklist

	return post_checklist.of_stage(
		job.route, job.stage, workplace, job.order.production_item, job.order.name, [RECORD]
	)


def checklist_post(session):
	job = in_session(session)[1]
	return _checklist(job, session.workplace) if job else None


def record(workplace, employee, qty, rejected=0, order=None, operation=None):
	return _atomic(lambda: _record(workplace, employee, qty, rejected, order, operation))


def _record(workplace, employee, qty, rejected, order, operation):
	from erpnext.manufacturing.flow import engine, post_checklist

	good, bad = _whole(qty, _("Done")), _whole(rejected, _("Rejected Qty"))
	if not good + bad:
		frappe.throw(_("Enter how many are done"))
	job = chosen(workplace, {"work_order": order, OPERATION: operation})[1]
	if not job:
		frappe.throw(_("Workplace {0} has no running Work Order to count parts for").format(workplace))
	requirements.check_layout(job.route, job.order.bom_no)
	_lock(job.order.name)
	warnings = _check_sources(
		sources(job.order.name, job.route, job.stage, job.order.bom_no, lock=True), good + bad
	)
	post = _checklist(job, workplace)
	passed = post_checklist.before(post, job.stage)
	company = frappe.db.get_value("Work Order", job.order.name, "company")
	doc = frappe.get_doc(
		{
			"doctype": "Production Count",
			"work_order": job.order.name,
			"route": job.route,
			"branch": job.stage.branch,
			"operation": job.stage.operation,
			"stage_name": job.stage.stage_name,
			"company": company,
			"qty": good,
			"rejected_qty": bad,
			"stock_entry": _write_off(job, bad, company),
			"workplace": workplace,
			"employee": employee,
			"production_shift": engine.current_shift(employee),
		}
	)
	doc.insert(ignore_permissions=True)
	notes = actions.run_for(
		job.route,
		actions.AFTER_PASS,
		job.stage,
		count=doc,
		work_order=job.order.name,
		row=frappe._dict(workplace=workplace, employee=employee),
	)
	post_checklist.close(post, doc.doctype, doc.name, employee)
	return doc, [*_result(job, good, bad, doc.stock_entry), *warnings, *passed, *notes]


def _result(job, good, bad, entry):
	done = job.good + good
	need = job.needed
	return [
		_("Done {0} of {1}").format(done, need),
		*([_("Rejected {0} pcs, materials written off: {1}").format(bad, entry or "—")] if bad else []),
		*([_("More than the Work Order needs: check the number")] if done > need else []),
	]


def _last(workplace):
	return frappe.db.get_value(
		"Production Count",
		{"workplace": workplace, "cancelled": 0, "creation": (">", add_days(now_datetime(), -1))},
		"name",
		order_by="creation desc, name desc",
	)


def _spare(doc, lock=False):
	stage = next(row for row in routes.route_doc(doc.route).stages if row.operation == doc.operation)
	branch = routes.counted_branch(doc.route, stage)
	bom = frappe.db.get_value("Work Order", doc.work_order, "bom_no")
	upcoming = next((row for row in routes.path(doc.route, stage.branch, bom) if row.idx > stage.idx), None)
	if upcoming:
		used = _totals(doc.work_order, upcoming.operation, lock)
		taken = used.good + used.rejected
	else:
		taken = _taken(doc.work_order, doc.route, branch, bom, lock)
	return _totals(doc.work_order, doc.operation, lock).good - taken


def undoable(workplace):
	name = _last(workplace) if workplace else None
	doc = name and frappe.get_doc("Production Count", name)
	return doc if doc and _spare(doc) >= doc.qty else None


def undo(workplace):
	return _atomic(lambda: _undo(workplace))


def _undo(workplace):
	name = _last(workplace)
	if not name:
		frappe.throw(_("There is no record to cancel on this workplace"))
	_lock(frappe.db.get_value("Production Count", name, "work_order"))
	doc = frappe.get_doc("Production Count", name, for_update=True)
	if _spare(doc, lock=True) < doc.qty:
		frappe.throw(_("The parts of the last record are already used by the next stage"))
	if doc.stock_entry:
		entry = frappe.get_doc("Stock Entry", doc.stock_entry)
		entry.flags.ignore_permissions = True
		entry.cancel()
	doc.db_set("cancelled", 1)
	return doc


def _order_row(job):
	order = job.order
	return {
		"name": order.name,
		"item_code": order.production_item,
		"item_name": order.item_name,
		"qty": job.needed,
		"started": job.good,
		"left": job.left,
		"produced_qty": flt(order.produced_qty),
		"sales_order": order.sales_order,
		"customer": frappe.db.get_value("Sales Order", order.sales_order, "customer_name")
		if order.sales_order
		else None,
		"planned_start": order.planned_start_date,
		"progress": _("{0}: done {1} of {2}").format(job.stage.stage_name, job.good, job.needed),
	}


def _orders(found, job, context):
	order = context.get("work_order")
	picks = [
		_pick(found, name, context.get(OPERATION)) or _pick(found, name)
		for name in dict.fromkeys(row.order.name for row in found)
	]
	return {
		"title": _("Work Order for the parts"),
		"active": order,
		"auto": not order,
		"next": job.order.name if job else None,
		"queue": [_order_row(row) for row in picks],
	}


def _source_line(row):
	ready = _("{0}: ready {1} pcs").format(row.stage_name, row.ready)
	return ready if row.per == 1 else _("{0}, {1} per piece").format(ready, row.per)


def next_step(job):
	return {
		"title": job.stage.stage_name,
		"position": _("Done {0} of {1}").format(job.good, job.needed)
		+ (" · " + _("rejected {0}").format(job.rejected) if job.rejected else ""),
		"todo": [
			*(_source_line(row) for row in job.sources),
			*([_("You can make {0} pcs now").format(job.can)] if job.can is not None else []),
			_("Enter how many are done and press «{0}»").format(COMMANDS[RECORD][0])
			if job.can != 0
			else _("Nothing to work with yet: wait for the previous stage"),
		],
		"ready": 0,
		"steps": [],
	}


def in_session(session):
	from erpnext.manufacturing.flow import post_flow, scanner

	if session.script != post_flow.NAME or (session.state or scanner.IDLE) != scanner.IDLE:
		return [], None
	return chosen(session.workplace, session.context)


def session_panel(session):
	from erpnext.manufacturing.flow import active_order, post_flow

	if session.script != post_flow.NAME:
		return {}
	found, job = in_session(session)
	if not job:
		return {"hidden_commands": list(COMMANDS), "hidden_fields": [OPERATION, *FIELDS]}
	here = {row.stage.operation for row in found if row.order.name == job.order.name}
	return {
		"hidden_commands": [] if undoable(session.workplace) else [UNDO],
		"hidden_fields": [] if len(here) > 1 else [OPERATION],
		"step_fields": [*([OPERATION] if len(here) > 1 else []), *FIELDS],
		**(
			{}
			if active_order.is_entry(session.workplace)
			else {"work_orders": _orders(found, job, session.context)}
		),
	}


def progress(order, route, stage):
	job = _job(order, route, stage)
	return {"done": job.good, "rejected": job.rejected, "needed": job.needed, "can": job.can}


def ready_of(order, route, branch):
	stages = routes.path(route, branch.branch_name, order.bom_no)
	if not stages:
		return 0
	return _totals(order.name, stages[-1].operation).good - _taken(order.name, route, branch, order.bom_no)
