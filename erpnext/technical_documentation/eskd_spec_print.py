# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt

"""PDF «Специфікація ЄСКД» (ГОСТ 2.106, form 1 / 1a, title blocks form 2 / 2a).

Pages are laid out here, not by CSS: every printed line is 8 mm, a block «blank line +
position (all of its lines, with its group title)» is never split between sheets, and a
section title always travels with its first position.
"""

import base64
import io
import subprocess
import textwrap

import frappe
from frappe import _
from frappe.utils import flt
from frappe.utils.file_manager import save_file

from erpnext.technical_documentation.bom_eskd import get_eskd_spec

# Used only when the Print Format has no `layout` block; the real values live at the top of the
# Print Format «ESKD Specification» next to the column widths and row height they depend on.
DEFAULT_LAYOUT = {
	"first_page_lines": 29,
	"next_page_lines": 32,
	"title_chars": 30,
	"designation_chars": 30,
	"note_chars": 10,
	"blank_rows": False,
	"piece_uoms": ["шт.", "шт", "Nos", "pcs"],
}
LETTERS = ("П", "Е", "Т", "О", "О1", "О2", "О3", "А", "Б")
SIGNATURES = ("developer", "checker", "tech_control", "norm_control", "approver")
TEMPLATE = "erpnext/technical_documentation/templates/eskd_spec.html"
PRINT_FORMAT = "ESKD Specification"
CONTEXT_METHOD = "erpnext.technical_documentation.eskd_spec_print.get_print_context"
STANDALONE_PREAMBLE = (
	"{% if pages is not defined %}"
	'{% set data = frappe.call("' + CONTEXT_METHOD + '", bom=doc.name) %}'
	"{% set pages = data.pages %}{% set header = data.header %}"
	"{% set letter = data.letter %}{% set signatures = data.signatures %}"
	"{% endif %}\n"
)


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


def read_layout(source):
	"""The `{% set layout = {...} %}` block at the top of the Print Format, over the defaults."""
	layout = dict(DEFAULT_LAYOUT)
	empty = {"pages": [], "header": {}, "letter": "", "signatures": {}}
	try:
		module = frappe.get_jenv().from_string(source).make_module(empty)
	except Exception:
		frappe.log_error(title="ESKD Specification: layout block is not readable")
		return layout
	custom = getattr(module, "layout", None)
	if isinstance(custom, dict):
		layout.update({key: custom[key] for key in DEFAULT_LAYOUT if key in custom})
	return layout


def _note(row, layout):
	"""Unit of measure goes to the note column unless the quantity is in pieces."""
	note = row.get("note") or ""
	uom = row.get("uom")
	if uom and uom not in layout["piece_uoms"]:
		return f"{uom} {note}".strip()
	return note


def build_blocks(spec, layout):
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

			title_lines = _wrap(row["title"], layout["title_chars"])
			designation_lines = _wrap(row["designation"], layout["designation_chars"])
			note_lines = _wrap(_note(row, layout), layout["note_chars"])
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

			block = [_line()] if layout["blank_rows"] and not first else []
			if index == 0:
				block += [*header, *([_line()] if layout["blank_rows"] else [])]
			block += lines
			blocks.append(block)
			first = False
	return blocks


def paginate(blocks, layout):
	first_lines, next_lines = layout["first_page_lines"], layout["next_page_lines"]
	pages, current, capacity = [], [], first_lines
	for block in blocks:
		if current and len(current) + len(block) > capacity:
			pages.append(current)
			current, capacity = [], next_lines
		current += block
	pages.append(current)
	for number, page in enumerate(pages):
		size = first_lines if number == 0 else next_lines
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


def template_source():
	"""The layout lives in the Print Format «ESKD Specification»; the file is only its first copy."""
	html = frappe.db.get_value("Print Format", PRINT_FORMAT, "html")
	if html:
		return html
	return frappe.read_file(
		frappe.get_app_path("erpnext", "technical_documentation/templates/eskd_spec.html")
	)


def build_context(spec, signatures, letter, layout):
	pages = paginate(build_blocks(spec, layout), layout)
	return {
		"pages": pages,
		"header": spec["header"],
		"letter": letter or "",
		"signatures": {key: _person(signatures.get(key)) for key in SIGNATURES},
		"_": _,
	}


def render(spec, signatures, letter, source=None):
	source = source or template_source()
	return frappe.render_template(source, build_context(spec, signatures, letter, read_layout(source)))


def ensure_print_format():
	"""Seed the editable Print Format once; later edits in the desk are never overwritten."""
	if frappe.db.exists("Print Format", PRINT_FORMAT):
		return
	source = frappe.read_file(
		frappe.get_app_path("erpnext", "technical_documentation/templates/eskd_spec.html")
	)
	frappe.get_doc(
		{
			"doctype": "Print Format",
			"name": PRINT_FORMAT,
			"doc_type": "BOM",
			"module": "Technical Documentation",
			"standard": "No",
			"custom_format": 1,
			"print_format_type": "Jinja",
			"html": STANDALONE_PREAMBLE + source,
			"default_print_language": "uk",
		}
	).insert(ignore_permissions=True)


@frappe.whitelist()
def get_print_context(bom: str, letter: str | None = None):
	"""Context of the Print Format when it is opened from the standard Print view of a BOM."""
	frappe.has_permission("BOM", "read", bom, throw=True)
	defaults = get_print_defaults()
	letter = letter or defaults["letter"]
	signatures = {key: defaults[key] for key in SIGNATURES}
	context = build_context(get_eskd_spec(bom), signatures, letter, read_layout(template_source()))
	context.pop("_")
	return frappe._dict(context)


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
	pdf = make_pdf(html)
	filename = f"{spec['header']['designation'] or bom}.pdf".replace("/", "-")

	if frappe.db.get_value("BOM", bom, "docstatus") == 1:
		save_file(filename, pdf, "BOM", bom, is_private=1)

	frappe.local.response.filename = filename
	frappe.local.response.filecontent = pdf
	frappe.local.response.type = "pdf"


PDF_OPTIONS = {
	"page-size": "A4",
	"margin-top": "0mm",
	"margin-bottom": "0mm",
	"margin-left": "0mm",
	"margin-right": "0mm",
	"disable-smart-shrinking": "",
	"disable-javascript": "",
	"disable-local-file-access": "",
	"print-media-type": None,
	"background": None,
	"quiet": None,
	"encoding": "UTF-8",
}


def make_pdf(html):
	"""wkhtmltopdf with exact zero margins.

	`frappe.utils.pdf.get_pdf` forces a 15 mm top and bottom margin on any page without a
	header/footer block, which shifts the sheet down and spills the title block onto a second page.
	"""
	import pdfkit

	return pdfkit.from_string(html, options=dict(PDF_OPTIONS))


@frappe.whitelist()
def render_spec_preview(bom: str, template_html: str | None = None, zoom: float = 1.5):
	"""PNG of the sheets as wkhtmltopdf lays them out, plus the real PDF page count.

	For checking the layout without opening a PDF: `pdf_pages` greater than `sheets` means the
	content overflows an A4 sheet. `template_html` previews an unsaved layout (System Manager).
	"""
	frappe.has_permission("BOM", "read", bom, throw=True)
	if template_html:
		frappe.only_for("System Manager")
	defaults = get_print_defaults()
	signatures = {key: defaults[key] for key in SIGNATURES}
	spec = get_eskd_spec(bom)
	source = template_html or template_source()
	layout = read_layout(source)
	html = render(spec, signatures, defaults["letter"], source)

	from pypdf import PdfReader

	pdf_pages = len(PdfReader(io.BytesIO(make_pdf(html))).pages)
	result = subprocess.run(
		[
			"wkhtmltoimage",
			"--encoding",
			"utf-8",
			"--width",
			str(int(794 * zoom)),
			"--zoom",
			str(zoom),
			"--quality",
			"100",
			"--format",
			"png",
			"--disable-smart-width",
			"-",
			"-",
		],
		input=html.encode("utf-8"),
		capture_output=True,
		timeout=60,
	)
	if result.returncode != 0:
		frappe.throw(_("Failed to render HTML to image"))
	return {
		"image_base64": base64.b64encode(result.stdout).decode("ascii"),
		"sheets": len(paginate(build_blocks(spec, layout), layout)),
		"pdf_pages": pdf_pages,
		"zoom": zoom,
	}


@frappe.whitelist()
def get_print_defaults():
	values = {
		key: frappe.defaults.get_user_default(f"eskd_print_{key}") or "" for key in (*SIGNATURES, "letter")
	}
	if not values["developer"]:
		values["developer"] = frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "name") or ""
	return values
