# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt

"""PDF «Специфікація ЄСКД» (ГОСТ 2.106, form 1 / 1a, title blocks form 2 / 2a).

Pages are laid out here, not by CSS: every printed line is 8 mm, a block «blank line +
position (all of its lines, with its group title)» is never split between sheets, and a
section title always travels with its first position.
"""

import textwrap

import frappe
from frappe import _
from frappe.utils import flt
from frappe.utils.file_manager import save_file
from frappe.utils.pdf import get_pdf

from erpnext.technical_documentation.bom_eskd import get_eskd_spec

FIRST_PAGE_LINES = 29
NEXT_PAGE_LINES = 32
TITLE_CHARS = 30
DESIGNATION_CHARS = 30
NOTE_CHARS = 10
LETTERS = ("П", "Е", "Т", "О", "О1", "О2", "О3", "А", "Б")
SIGNATURES = ("developer", "checker", "tech_control", "norm_control", "approver")
TEMPLATE = "erpnext/technical_documentation/templates/eskd_spec.html"


def _wrap(text, width):
	lines = []
	for paragraph in str(text or "").splitlines() or [""]:
		lines += textwrap.wrap(paragraph, width) or [""]
	return lines


def _qty(value):
	value = flt(value)
	return str(int(value)) if value == int(value) else f"{value:g}".replace(".", ",")


def _line(**values):
	return {"format": "", "pos": "", "designation": "", "title": "", "qty": "", "note": "", **values}


def build_blocks(spec):
	"""Unbreakable groups of printed lines, in document order."""
	blocks, first = [], True
	for section in spec["sections"]:
		header = [_line(title=section["title"], section=True)]
		current_group = None
		for index, row in enumerate(section["rows"]):
			lines = []
			if row.get("group_title") and row["group_title"] != current_group:
				lines.append(_line(title=row["group_title"], group=True))
			current_group = row.get("group_title")

			title_lines = _wrap(row["title"], TITLE_CHARS)
			designation_lines = _wrap(row["designation"], DESIGNATION_CHARS)
			note_lines = _wrap(row.get("note"), NOTE_CHARS)
			for i in range(max(len(title_lines), len(designation_lines), len(note_lines))):
				lines.append(
					_line(
						format=(row.get("format") or "") if i == 0 else "",
						pos=(row.get("position") or "") if i == 0 else "",
						designation=designation_lines[i] if i < len(designation_lines) else "",
						title=title_lines[i] if i < len(title_lines) else "",
						qty=_qty(row["qty"]) if i == 0 and row.get("qty") else "",
						note=note_lines[i] if i < len(note_lines) else "",
					)
				)

			block = [] if first else [_line()]
			if index == 0:
				block += [*header, _line()]
			block += lines
			blocks.append(block)
			first = False
	return blocks


def paginate(blocks):
	pages, current, capacity = [], [], FIRST_PAGE_LINES
	for block in blocks:
		if current and len(current) + len(block) > capacity:
			pages.append(current)
			current, capacity = [], NEXT_PAGE_LINES
		current += block
	pages.append(current)
	for number, page in enumerate(pages):
		size = FIRST_PAGE_LINES if number == 0 else NEXT_PAGE_LINES
		page += [_line() for _i in range(size - len(page))]
	return pages


def _person(employee):
	if not employee:
		return ""
	first, last, full = frappe.db.get_value(
		"Employee", employee, ["first_name", "last_name", "employee_name"]
	)
	if last and first:
		return f"{last} {first[0]}."
	return full or ""


def render(spec, signatures, letter):
	pages = paginate(build_blocks(spec))
	return frappe.render_template(
		TEMPLATE,
		{
			"pages": pages,
			"header": spec["header"],
			"letter": letter or "",
			"signatures": {key: _person(signatures.get(key)) for key in SIGNATURES},
			"_": _,
		},
	)


@frappe.whitelist()
def eskd_spec_pdf(
	bom: str,
	letter: str | None = None,
	developer: str | None = None,
	checker: str | None = None,
	tech_control: str | None = None,
	norm_control: str | None = None,
	approver: str | None = None,
):
	if letter and letter not in LETTERS:
		frappe.throw(_("Invalid letter {0}").format(letter))
	signatures = {
		"developer": developer,
		"checker": checker,
		"tech_control": tech_control,
		"norm_control": norm_control,
		"approver": approver,
	}
	for key, value in {**signatures, "letter": letter}.items():
		frappe.defaults.set_user_default(f"eskd_print_{key}", value or "")

	spec = get_eskd_spec(bom)
	html = render(spec, signatures, letter)
	pdf = get_pdf(
		html,
		{
			"page-size": "A4",
			"margin-top": "0mm",
			"margin-bottom": "0mm",
			"margin-left": "0mm",
			"margin-right": "0mm",
			"disable-smart-shrinking": "",
		},
	)
	filename = f"{spec['header']['designation'] or bom}.pdf".replace("/", "-")

	if frappe.db.get_value("BOM", bom, "docstatus") == 1:
		save_file(filename, pdf, "BOM", bom, is_private=1)

	frappe.local.response.filename = filename
	frappe.local.response.filecontent = pdf
	frappe.local.response.type = "pdf"


@frappe.whitelist()
def get_print_defaults():
	values = {
		key: frappe.defaults.get_user_default(f"eskd_print_{key}") or "" for key in (*SIGNATURES, "letter")
	}
	if not values["developer"]:
		values["developer"] = frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "name") or ""
	return values
