import frappe
from frappe.utils import flt


@frappe.whitelist()
def get_attachment_progress(sales_order: str | None):
	"""Return per-item planned vs attached counts and Package status breakdown."""
	if not sales_order or not frappe.db.exists("Sales Order", sales_order):
		return {}

	so = frappe.get_doc("Sales Order", sales_order, check_permission="read")
	return attachment_progress(so)


def attachment_progress(so):
	planned = {}
	for it in so.get("items") or []:
		if not it.item_code:
			continue
		qty = flt(it.qty)
		if (it.get("source_type") or "Direct") == "Direct":
			planned[it.item_code] = planned.get(it.item_code, 0) + qty

	attached = _attached_qty_by_item(so)

	rows = []
	for code in sorted(set(list(planned) + list(attached))):
		p = planned.get(code, 0)
		a = attached.get(code, 0)
		pct = round(min(a, p) / p * 100, 1) if p else (100.0 if a else 0.0)
		rows.append(
			{
				"item_code": code,
				"planned": p,
				"attached": a,
				"remaining": max(p - a, 0),
				"over": max(a - p, 0) if p else 0,
				"pct": pct,
			}
		)

	total_planned = sum(planned.values())
	total_attached = sum(attached.values())

	package_names = set()
	for sopkg in so.get("packages") or []:
		if sopkg.package:
			package_names.add(sopkg.package)
	for sop in so.get("pallets") or []:
		if sop.pallet:
			for n in frappe.get_all(
				"Package",
				filters={"pallet": sop.pallet, "docstatus": ["<", 2]},
				pluck="name",
			):
				package_names.add(n)
	for sob in so.get("bpaks") or []:
		if sob.bpak:
			for n in frappe.get_all(
				"Package",
				filters={"bpak": sob.bpak, "docstatus": ["<", 2]},
				pluck="name",
			):
				package_names.add(n)

	packages = (
		frappe.get_all(
			"Package",
			filters={"name": ["in", sorted(package_names)]},
			fields=["name", "status", "bpak", "pallet", "delivery_note", "docstatus"],
			order_by="name asc",
		)
		if package_names
		else []
	)
	pkg_status = {"Draft": 0, "Packed": 0, "Shipped": 0, "Cancelled": 0}
	for package in packages:
		s = package.status or "Draft"
		pkg_status[s] = pkg_status.get(s, 0) + 1

	pallet_status = {"Draft": 0, "Packed": 0, "Shipped": 0, "Cancelled": 0}
	for sop in so.get("pallets") or []:
		if sop.pallet:
			s = frappe.db.get_value("Pallet", sop.pallet, "status") or "Draft"
			pallet_status[s] = pallet_status.get(s, 0) + 1

	tree = _build_attachment_tree(so, packages)

	return {
		"rows": rows,
		"total_planned": total_planned,
		"total_attached": total_attached,
		"overall_pct": packing_percentage(total_planned, total_attached),
		"package_count": len(package_names),
		"package_status": pkg_status,
		"pallet_count": len(so.get("pallets") or []),
		"pallet_status": pallet_status,
		"bpak_count": len(so.get("bpaks") or []),
		"tree": tree,
	}


def packing_percentage(planned, attached):
	return round(min(attached, planned) / planned * 100, 1) if planned else (100.0 if attached else 0.0)


def get_bpak_progress_by_name(bpak_names):
	if not bpak_names:
		return {}

	bpaks = frappe.get_all(
		"BpAK",
		filters={"name": ["in", bpak_names]},
		fields=["name", "serial_no", "status", "bpak_template_name"],
	)
	progress = {
		bpak.name: {
			"bpak": bpak.name,
			"serial_no": bpak.serial_no,
			"status": bpak.status,
			"template_name": bpak.bpak_template_name,
			"planned_qty": 0,
			"packed_qty": 0,
			"package_count": 0,
		}
		for bpak in bpaks
	}
	if not progress:
		return progress

	for item in frappe.get_all(
		"BpAK Planned Item",
		filters={"parent": ["in", list(progress)], "parenttype": "BpAK"},
		fields=["parent", "qty"],
	):
		progress[item.parent]["planned_qty"] += int(item.qty or 0)

	packages = frappe.get_all(
		"Package",
		filters={"bpak": ["in", list(progress)], "docstatus": ["<", 2]},
		fields=["name", "bpak"],
	)
	pkg_to_bpak = {package.name: package.bpak for package in packages}
	for bpak in pkg_to_bpak.values():
		progress[bpak]["package_count"] += 1

	if pkg_to_bpak:
		for item in frappe.get_all(
			"Package Item",
			filters={"parent": ["in", list(pkg_to_bpak)], "parenttype": "Package"},
			fields=["parent", "qty"],
		):
			progress[pkg_to_bpak[item.parent]]["packed_qty"] += int(item.qty or 0)
	return progress


def _build_attachment_tree(so, packages):
	by_name = {package.name: package for package in packages}
	for package in packages:
		package["items"] = []
	if by_name:
		items = frappe.get_all(
			"Package Item",
			filters={"parent": ["in", list(by_name)], "parenttype": "Package"},
			fields=["parent", "item_code", "item_name", "qty", "serial_no"],
			order_by="idx asc",
		)
		for item in items:
			by_name[item.pop("parent")]["items"].append(item)

	seen = set()
	pallets = []
	for sop in so.get("pallets") or []:
		if not sop.pallet:
			continue
		pkg_nodes = [
			package for package in packages if package.pallet == sop.pallet and package.docstatus < 2
		]
		seen.update(package.name for package in pkg_nodes)
		pallet = frappe.db.get_value("Pallet", sop.pallet, ["status", "bpak"], as_dict=True) or {}
		pallets.append(
			{
				"name": sop.pallet,
				"status": pallet.get("status"),
				"bpak": pallet.get("bpak"),
				"packages": pkg_nodes,
			}
		)

	linked_bpaks = [row.bpak for row in (so.get("bpaks") or []) if row.bpak]
	bpak_names = list(dict.fromkeys([*linked_bpaks, *(package.bpak for package in packages if package.bpak)]))
	bpak_progress = get_bpak_progress_by_name(bpak_names)
	bpaks = []
	for name in linked_bpaks:
		pkg_nodes = [
			package
			for package in packages
			if package.bpak == name and package.docstatus < 2 and package.name not in seen
		]
		seen.update(package.name for package in pkg_nodes)
		planned = []
		if not pkg_nodes:
			planned = frappe.get_all(
				"BpAK Planned Item",
				filters={"parent": name, "parenttype": "BpAK"},
				fields=["item_code", "qty"],
				order_by="idx asc",
			)
		bpaks.append(
			{
				"name": name,
				"status": bpak_progress.get(name, {}).get("status"),
				"packages": pkg_nodes,
				"planned": planned,
			}
		)

	loose_packages = [package for package in packages if package.name not in seen]
	return {
		"pallets": pallets,
		"bpaks": bpaks,
		"packages": loose_packages,
		"bpak_progress": bpak_progress,
	}


def _attached_qty_by_item(so):
	seen_packages = set()
	for sopkg in so.get("packages") or []:
		if sopkg.package:
			seen_packages.add(sopkg.package)
	for sop in so.get("pallets") or []:
		if sop.pallet:
			for n in frappe.get_all(
				"Package",
				filters={"pallet": sop.pallet, "docstatus": ["<", 2]},
				pluck="name",
			):
				seen_packages.add(n)
	for sob in so.get("bpaks") or []:
		if sob.bpak:
			for n in frappe.get_all(
				"Package",
				filters={"bpak": sob.bpak, "docstatus": ["<", 2]},
				pluck="name",
			):
				seen_packages.add(n)
	if not seen_packages:
		return {}
	rows = frappe.get_all(
		"Package Item",
		filters={"parent": ["in", list(seen_packages)], "parenttype": "Package"},
		fields=["item_code", "qty"],
	)
	out = {}
	for r in rows:
		if not r.item_code:
			continue
		out[r.item_code] = out.get(r.item_code, 0) + float(r.qty or 0)
	return out


def update_so_progress(sales_order):
	"""Recompute attachment status indicators on SO child rows. Safe to call
	from Package/Pallet/BpAK hooks. Does NOT touch per_delivered / per_billed."""
	if not sales_order:
		return
	if not frappe.db.exists("Sales Order", sales_order):
		return

	so = frappe.get_doc("Sales Order", sales_order)
	dirty = False

	for sopkg in so.get("packages") or []:
		if not sopkg.package:
			continue
		status = frappe.db.get_value("Package", sopkg.package, "status")
		if status and sopkg.status != status:
			sopkg.db_set("status", status, update_modified=False)
			dirty = True

	for sop in so.get("pallets") or []:
		if not sop.pallet:
			continue
		status = frappe.db.get_value("Pallet", sop.pallet, "status")
		pkg_count = frappe.db.count("Package", {"pallet": sop.pallet, "docstatus": ["<", 2]})
		if status and sop.status != status:
			sop.db_set("status", status, update_modified=False)
			dirty = True
		if sop.package_count != pkg_count:
			sop.db_set("package_count", pkg_count, update_modified=False)
			dirty = True

	for sob in so.get("bpaks") or []:
		if not sob.bpak:
			continue
		status = frappe.db.get_value("BpAK", sob.bpak, "status")
		if status and sob.status != status:
			sob.db_set("status", status, update_modified=False)
			dirty = True

	return dirty
