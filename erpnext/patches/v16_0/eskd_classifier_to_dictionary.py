import frappe
from frappe.utils.nestedset import rebuild_tree

CLASSIFIER = "ESKD Classifier"
DICTIONARY = "ESKD Dictionary Entry"
REFERENCES = (("ESKD Designation", "classifier"),)


def execute():
	"""The imported classifier becomes a read-only dictionary; the classifier itself is filled by hand.

	Every imported node is copied into `ESKD Dictionary Entry` (Ukrainian title only). The classifier
	then keeps only what somebody already worked on: active nodes, nodes with their own title, notes or
	company titles, nodes a designation points at, and the parents of all of those."""
	if not (frappe.db.table_exists(CLASSIFIER) and frappe.db.table_exists(DICTIONARY)):
		return
	columns = set(frappe.db.get_table_columns(CLASSIFIER))
	imported = "original_title" in columns

	if frappe.db.count(DICTIONARY) == 0:
		title = "COALESCE(NULLIF(original_title, ''), title)" if imported else "title"
		frappe.db.sql(
			f"""
			INSERT INTO `tab{DICTIONARY}`
				(name, creation, modified, modified_by, owner, docstatus, idx,
				 code, title, level, parent_code, is_group, notes)
			SELECT name, creation, modified, modified_by, owner, 0, 0,
				name, {title}, level, NULLIF(parent_eskd_classifier, ''), is_group, notes
			FROM `tab{CLASSIFIER}`
			"""
		)

	nodes = frappe.db.sql(
		f"SELECT name, is_active, title, notes{', original_title' if imported else ''} "
		f"FROM `tab{CLASSIFIER}`",
		as_dict=True,
	)
	worked_on = {
		n.name
		for n in nodes
		if n.is_active or n.notes or (imported and n.original_title and n.title != n.original_title)
	}
	worked_on |= set(
		frappe.db.sql_list(
			f"SELECT DISTINCT parent FROM `tabESKD Classifier Company Title` WHERE parenttype = '{CLASSIFIER}'"
		)
	)
	for doctype, field in REFERENCES:
		if frappe.db.table_exists(doctype):
			worked_on |= set(
				frappe.db.sql_list(f"SELECT DISTINCT `{field}` FROM `tab{doctype}` WHERE `{field}` != ''")
			)

	keep = {code[:n] for code in worked_on if code for n in range(2, len(code) + 1)}
	drop = [n.name for n in nodes if n.name not in keep]
	for start in range(0, len(drop), 5000):
		chunk = drop[start : start + 5000]
		frappe.db.sql(f"DELETE FROM `tab{CLASSIFIER}` WHERE name IN %(names)s", {"names": chunk})
	frappe.db.commit()  # nosemgrep

	rebuild_tree(CLASSIFIER)
