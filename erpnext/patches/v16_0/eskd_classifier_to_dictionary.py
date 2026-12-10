import frappe

CLASSIFIER = "ESKD Classifier"
DICTIONARY = "ESKD Dictionary Entry"


def execute():
	"""The imported classifier becomes a read-only dictionary; the classifier itself starts empty.

	Every node, active or not, is copied into `ESKD Dictionary Entry` (Ukrainian title only) and then
	removed from `ESKD Classifier`, which is filled by hand from now on."""
	if not (frappe.db.table_exists(CLASSIFIER) and frappe.db.table_exists(DICTIONARY)):
		return
	imported = "original_title" in set(frappe.db.get_table_columns(CLASSIFIER))
	title = "COALESCE(NULLIF(original_title, ''), title)" if imported else "title"

	frappe.db.sql(
		f"""
		INSERT IGNORE INTO `tab{DICTIONARY}`
			(name, creation, modified, modified_by, owner, docstatus, idx,
			 code, title, level, parent_code, is_group, notes)
		SELECT name, creation, modified, modified_by, owner, 0, 0,
			name, {title}, level, NULLIF(parent_eskd_classifier, ''), is_group, notes
		FROM `tab{CLASSIFIER}`
		"""
	)
	frappe.db.sql(f"DELETE FROM `tabESKD Classifier Company Title` WHERE parenttype = '{CLASSIFIER}'")
	frappe.db.sql(f"DELETE FROM `tab{CLASSIFIER}`")
	frappe.db.commit()  # nosemgrep
