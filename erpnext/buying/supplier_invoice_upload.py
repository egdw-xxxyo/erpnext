import re
from contextlib import closing
from datetime import date, datetime, time
from html import escape, unescape
from io import BytesIO
from pathlib import Path
from shutil import copyfileobj
from struct import unpack_from
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

import frappe
import xlrd
from frappe import _
from frappe.core.api.file import get_max_extract_size
from frappe.core.doctype.file.file import File
from frappe.core.doctype.file.utils import generate_file_name, get_safe_file_name
from frappe.utils import fmt_money
from frappe.utils.file_manager import check_max_file_size
from frappe.utils.pdf import get_file_data_from_writer, get_pdf
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils.cell import get_column_letter, range_boundaries
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.print_settings import PrintArea
from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfWriter
from pypdf.errors import PdfReadError

DOCTYPE = "Consolidated Purchase Order"
PDF_FIELD = "invoice_pdf"
SOURCE_FIELD = "supplier_invoices"
PURCHASE_INVOICE = "Purchase Invoice"
PURCHASE_INVOICE_PDF_FIELD = "custom_recurring_invoice_pdf"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}
MAX_SPREADSHEET_CELLS = 30_000
MAX_SPREADSHEET_AREAS = 16
MAX_IMAGE_PIXELS = 25_000_000
PAPER_SIZES = {"1": "Letter", "5": "Legal", "8": "A3", "9": "A4", "11": "A5"}
HORIZONTAL_ALIGNMENTS = {1: "left", 2: "center", 3: "right", 5: "justify", 6: "centerContinuous"}
VERTICAL_ALIGNMENTS = {0: "top", 1: "center", 2: "bottom"}
PAGE_MARGINS = {0x0026: "left", 0x0027: "right", 0x0028: "top", 0x0029: "bottom"}
CELL_EDGES = ("left", "right", "top", "bottom")
NARROW_FONT_WIDTH = 0.68
EXCEL_COLUMN_CHARACTER_PT = 5.25


class SupplierInvoiceAttachment(File):
	def save_file(self, content=None, **kwargs):
		# Each order needs its own download name, even when the bytes were uploaded before.
		kwargs["ignore_existing_file_check"] = True
		return super().save_file(content, **kwargs)

	def _delete_file_on_disk(self):
		if not frappe.db.exists("File", {"file_url": self.file_url, "name": ["!=", self.name]}):
			self.delete_file_data_content()


@frappe.whitelist(methods=["POST"])
def upload_supplier_invoice():
	doctype, name, fieldname, is_new = _get_upload_target()
	filename, content = _uploaded_invoice()
	stem, extension = Path(filename).stem, Path(filename).suffix.lower()
	if extension == ".pdf":
		pdf = content
	elif extension == ".xlsx":
		pdf = _spreadsheet_to_pdf(content)
	elif extension == ".xls":
		pdf = _legacy_spreadsheet_to_pdf(content)
	elif extension in IMAGE_EXTENSIONS:
		pdf = _image_to_pdf(content)
	else:
		frappe.throw(_("Attach a PDF, XLSX, XLS, JPG or PNG supplier invoice."))

	prefix = "" if is_new else f"{name}-"
	if prefix and stem.startswith(prefix):
		prefix = ""
	try:
		file = _save_attachment(f"{prefix}{stem}.pdf", pdf, doctype, name, fieldname)
	except PdfReadError:
		frappe.throw(_("The supplier invoice PDF could not be read."))
	if extension != ".pdf":
		# Until the parent is saved, keep the original with the PDF selected by the form.
		source_doctype, source_name = ("File", file.name) if is_new else (doctype, name)
		source_field = SOURCE_FIELD if is_new or doctype == DOCTYPE else None
		_save_attachment(f"{prefix}{stem}{extension}", content, source_doctype, source_name, source_field)
	return file


def _get_upload_target():
	doctype, name, fieldname = (frappe.form_dict.get(key) for key in ("doctype", "docname", "fieldname"))
	if (
		not isinstance(name, str)
		or not name
		or (doctype, fieldname)
		not in (
			(DOCTYPE, PDF_FIELD),
			(PURCHASE_INVOICE, PURCHASE_INVOICE_PDF_FIELD),
		)
	):
		raise frappe.PermissionError
	draft_prefix = f"new-{doctype.lower().replace(' ', '-')}-"
	is_new = name.startswith(draft_prefix) and name[len(draft_prefix) :].isalnum()
	if is_new:
		frappe.has_permission(doctype, "create", throw=True)
	else:
		doc = frappe.get_doc(doctype, name, check_permission="write")
		if doctype == DOCTYPE:
			from erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order import (
				COMPLETED_PROCUREMENT_STATUS,
			)

			if doc.docstatus == 2 or doc.procurement_completion_status == COMPLETED_PROCUREMENT_STATUS:
				frappe.throw(_("Supplier invoices can only be attached to an open consolidated order."))
		elif doc.docstatus != 0 or doc.get("custom_consolidated_purchase_order"):
			raise frappe.PermissionError
	return doctype, name, fieldname, is_new


def _uploaded_invoice():
	filename = getattr(frappe.local, "uploaded_filename", None)
	content = getattr(frappe.local, "uploaded_file", None)
	if uploaded := frappe.request.files.get("file"):
		# The generic uploader may optimize images. Convert and retain the uploaded bytes.
		uploaded.stream.seek(0)
		content = uploaded.stream.read()
	elif frappe.form_dict.library_file_name:
		file = frappe.get_doc("File", frappe.form_dict.library_file_name, check_permission="read")
		if file.is_remote_file or file.is_folder:
			frappe.throw(_("Select a supplier invoice stored in ERPNext."))
		filename, content = file.file_name, file.get_content(encodings=())
	if not filename or not content:
		frappe.throw(_("Select a supplier invoice to upload."))
	check_max_file_size(content)
	return get_safe_file_name(filename), content


def _safe_invoice_filename(filename):
	stem, extension = Path(filename).stem, Path(filename).suffix
	# Leave space for both the Frappe collision suffix and the filesystem name limit.
	stem = get_safe_file_name(stem).encode()[:120].decode(errors="ignore")
	return f"{stem}{extension}"


def _save_attachment(filename, content, doctype, name, fieldname):
	file = SupplierInvoiceAttachment(
		{
			"doctype": "File",
			"file_name": _safe_invoice_filename(filename),
			"content": content,
			"is_private": 1,
			"attached_to_doctype": doctype,
			"attached_to_name": name,
			"attached_to_field": fieldname,
		}
	)
	file.flags.ignore_duplicate_entry_error = True
	return file.insert()


def finalize_draft_supplier_invoices(order):
	if not order.get("__temporary_name"):
		return
	for row in order.supplier_invoices:
		if pdf := _finalize_draft_invoice(order, row.invoice_pdf, PDF_FIELD, SOURCE_FIELD):
			row.db_set({PDF_FIELD: pdf.file_url, "invoice_document": pdf.file_name}, update_modified=False)


def finalize_purchase_invoice_attachment(invoice, method=None):
	if invoice.get("__temporary_name") and invoice.get(PURCHASE_INVOICE_PDF_FIELD):
		if pdf := _finalize_draft_invoice(
			invoice, invoice.get(PURCHASE_INVOICE_PDF_FIELD), PURCHASE_INVOICE_PDF_FIELD
		):
			invoice.db_set(PURCHASE_INVOICE_PDF_FIELD, pdf.file_url, update_modified=False)


def _finalize_draft_invoice(doc, url, fieldname, source_field=None):
	file_name = frappe.db.exists(
		"File",
		{
			"attached_to_doctype": doc.doctype,
			"attached_to_name": doc.get("__temporary_name"),
			"attached_to_field": fieldname,
			"file_url": url,
			"owner": frappe.session.user,
		},
	)
	if not file_name:
		return None
	pdf = frappe.get_doc("File", file_name, for_update=True)
	for source in frappe.get_all(
		"File",
		filters={
			"attached_to_doctype": "File",
			"attached_to_name": file_name,
			"attached_to_field": SOURCE_FIELD,
			"owner": frappe.session.user,
		},
		pluck="name",
	):
		_finalize_attachment(frappe.get_doc("File", source, for_update=True), doc, source_field)
	_finalize_attachment(pdf, doc, fieldname)
	return pdf


def _finalize_attachment(file, doc, fieldname):
	old_url = file.file_url
	old_path = Path(file.get_full_path())
	filename = generate_file_name(_safe_invoice_filename(f"{doc.name}-{file.file_name}"), is_private=True)
	new_path = old_path.with_name(filename)
	with old_path.open("rb") as source, new_path.open("xb") as target:
		frappe.db.after_rollback.add(lambda: new_path.unlink(missing_ok=True))
		copyfileobj(source, target)
	file.db_set(
		{
			"attached_to_doctype": doc.doctype,
			"attached_to_name": doc.name,
			"attached_to_field": fieldname,
			"file_name": filename,
			"file_url": f"/private/files/{filename}",
		}
	)
	if not frappe.db.exists("File", {"file_url": old_url}):
		frappe.db.after_commit.add(lambda: old_path.unlink(missing_ok=True))
	file.create_attachment_record()


def _image_to_pdf(content):
	try:
		with Image.open(BytesIO(content), formats=["JPEG", "PNG"]) as image:
			if image.width * image.height > MAX_IMAGE_PIXELS:
				frappe.throw(_("The image is too large. Use a smaller scan of the supplier invoice."))
			image = ImageOps.exif_transpose(image).convert("RGBA")
	except (UnidentifiedImageError, Image.DecompressionBombError, OSError):
		frappe.throw(_("The supplier invoice image could not be read."))
	page_size = (1754, 1240) if image.width > image.height else (1240, 1754)
	image.thumbnail(tuple(size - 80 for size in page_size), Image.Resampling.LANCZOS)
	page = Image.new("RGB", page_size, "white")
	page.paste(image, ((page.width - image.width) // 2, (page.height - image.height) // 2), image)
	output = BytesIO()
	page.save(output, format="PDF", resolution=150)
	return output.getvalue()


def _spreadsheet_to_pdf(content):
	try:
		with ZipFile(BytesIO(content)) as archive:
			if sum(member.file_size for member in archive.infolist()) > get_max_extract_size():
				frappe.throw(_("The supplier invoice spreadsheet is too large to convert."))
		book = load_workbook(BytesIO(content), data_only=True, keep_links=False)
	except (BadZipFile, InvalidFileException, KeyError, OSError, ParseError, ValueError):
		frappe.throw(_("The supplier invoice spreadsheet could not be read."))
	with closing(book), closing(
		load_workbook(BytesIO(content), read_only=True, keep_links=False)
	) as formulas:
		return _print_workbook(book, formulas)


def _legacy_spreadsheet_to_pdf(content):
	book = None
	try:
		book = xlrd.open_workbook(
			file_contents=content, formatting_info=True, on_demand=True, ragged_rows=True
		)
		with closing(Workbook()) as printable:
			printable.remove(printable.active)
			cell_count = 0
			for index in range(book.nsheets):
				source = book.sheet_by_index(index)
				if source.visibility != 0 or not source.nrows or not source.ncols:
					continue
				cell_count += source.nrows * source.ncols
				if len(printable.worksheets) >= MAX_SPREADSHEET_AREAS or cell_count > MAX_SPREADSHEET_CELLS:
					frappe.throw(_("The supplier invoice spreadsheet is too large to convert."))
				bounds = _legacy_print_bounds(book, source)
				if bounds:
					target = printable.create_sheet(source.name)
					_copy_legacy_sheet(source, target, book, bounds)
					_apply_legacy_page_setup(book, index, target)
			return _print_workbook(printable)
	except (xlrd.XLRDError, IndexError, KeyError, OSError, ValueError):
		frappe.throw(_("The supplier invoice spreadsheet could not be read."))
	finally:
		if book is not None:
			book.release_resources()


def _legacy_print_bounds(book, sheet):
	for area in book.name_map.get("print_area", ()):
		if area.scope not in (-1, sheet.number):
			continue
		try:
			source, top, bottom, left, right = area.area2d()
		except xlrd.XLRDError:
			continue
		if source.number == sheet.number and top < bottom and left < right:
			return top, bottom, left, right

	values = {
		(row, col)
		for row, cells in enumerate(sheet.get_rows())
		for col, cell in enumerate(cells)
		if cell.ctype not in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK) and cell.value != ""
	}
	if not values:
		return None
	# Empty template merges can extend dozens of columns beyond the printable form.
	ends = {
		(bottom - 1, right - 1) for top, bottom, left, right in sheet.merged_cells if (top, left) in values
	}
	rows, cols = zip(*(values | ends), strict=True)
	top, bottom, left, right = min(rows), max(rows) + 1, min(cols), max(cols) + 1
	# Keep short, ruled signature lines below the last text without printing the rest of the template.
	for row in range(bottom, min(sheet.nrows, bottom + 3)):
		if any(_legacy_bottom_border(sheet, row, col) for col in range(left, min(right, sheet.row_len(row)))):
			bottom = row + 1
	return top, bottom, left, right


def _legacy_bottom_border(sheet, row, col):
	index = sheet.cell_xf_index(row, col)
	return index is not None and sheet.book.xf_list[index].border.bottom_line_style


def _copy_legacy_sheet(source, target, book, bounds):
	top, bottom, left, right = bounds
	for index in range(left, right):
		dimension = target.column_dimensions[get_column_letter(index + 1)]
		dimension.min = dimension.max = index + 1
		dimension.width = source.computed_column_width(index) / 256
		info = source.colinfo_map.get(index)
		dimension.hidden = bool(info and info.hidden)
	for row in range(top, bottom):
		if info := source.rowinfo_map.get(row):
			target.row_dimensions[row + 1].height = info.height / 20
			target.row_dimensions[row + 1].hidden = bool(info.hidden)
		for col in range(left, min(right, source.row_len(row))):
			cell = source.cell(row, col)
			result = target.cell(row + 1, col + 1, _legacy_cell_value(cell, book.datemode))
			if cell.xf_index is not None:
				_copy_legacy_cell_style(result, book, cell.xf_index)
	for start_row, end_row, start_col, end_col in source.merged_cells:
		if top <= start_row < bottom and left <= start_col < right:
			target.merge_cells(
				start_row=start_row + 1,
				start_column=start_col + 1,
				end_row=min(end_row, bottom),
				end_column=min(end_col, right),
			)
	# Cap the print region even if the source merge or formatted blanks extend further.
	target.print_area = f"{get_column_letter(left + 1)}{top + 1}:{get_column_letter(right)}{bottom}"


def _legacy_cell_value(cell, datemode):
	if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
		return None
	if cell.ctype == xlrd.XL_CELL_DATE:
		return xlrd.xldate_as_datetime(cell.value, datemode)
	if cell.ctype == xlrd.XL_CELL_ERROR:
		return xlrd.error_text_from_code[cell.value]
	if cell.ctype == xlrd.XL_CELL_BOOLEAN:
		return bool(cell.value)
	return cell.value


def _copy_legacy_cell_style(cell, book, index):
	xf = book.xf_list[index]
	if xf.font_index < len(book.font_list):
		font = book.font_list[xf.font_index]
		cell.font = Font(
			name=font.name, sz=font.height / 20, b=bool(font.bold or font.weight >= 700), i=bool(font.italic)
		)
	cell.alignment = Alignment(
		horizontal=HORIZONTAL_ALIGNMENTS.get(xf.alignment.hor_align),
		vertical=VERTICAL_ALIGNMENTS.get(xf.alignment.vert_align),
		wrap_text=bool(xf.alignment.text_wrapped),
	)
	cell.border = Border(
		**{side: Side(style="thin") for side in CELL_EDGES if getattr(xf.border, f"{side}_line_style")}
	)
	if fmt := book.format_map.get(xf.format_key):
		cell.number_format = fmt.format_str


def _apply_legacy_page_setup(book, index, sheet):
	# xlrd exposes the worksheet stream offsets, but not the BIFF Setup record.
	if book.mem is None:
		return
	offset = book._sh_abs_posn[index]
	while offset + 4 <= len(book.mem):
		code, length = unpack_from("<HH", book.mem, offset)
		start = offset + 4
		offset = start + length
		if code == 0x000A or offset > len(book.mem):
			break
		if code in PAGE_MARGINS and length == 8:
			margin = unpack_from("<d", book.mem, start)[0]
			if 0 <= margin <= 1.5:
				setattr(sheet.page_margins, PAGE_MARGINS[code], margin)
		elif code == 0x00A1 and length >= 12:
			paper_size, *_, flags = unpack_from("<6H", book.mem, start)
			if not flags & 0x0004:  # fNoPls means the printer settings are undefined.
				sheet.page_setup.paperSize = paper_size
				sheet.page_setup.orientation = "portrait" if flags & 0x0042 else "landscape"


def _print_workbook(book, formulas=None):
	areas = [
		(sheet, area)
		for sheet in book.worksheets
		if sheet.sheet_state == "visible"
		for area in _print_ranges(sheet)
	]
	cell_count = sum((right - left + 1) * (bottom - top + 1) for _, (left, top, right, bottom) in areas)
	if len(areas) > MAX_SPREADSHEET_AREAS or cell_count > MAX_SPREADSHEET_CELLS:
		frappe.throw(_("The supplier invoice spreadsheet is too large to convert."))
	pdf = PdfWriter()
	for sheet, bounds in areas:
		formula_sheet = formulas[sheet.title] if formulas else None
		html = _spreadsheet_table(sheet, formula_sheet, bounds)
		if not html:
			continue
		orientation = sheet.page_setup.orientation
		if orientation not in ("portrait", "landscape"):
			left, _, right, _ = bounds
			orientation = "landscape" if right - left >= 6 else "portrait"
		paper_size = PAPER_SIZES.get(str(sheet.page_setup.paperSize), "A4")
		options = {"page-size": paper_size, "orientation": orientation.title()}
		for side in CELL_EDGES:
			margin = getattr(sheet.page_margins, side)
			if margin is not None and 0 <= margin <= 1.5:
				options[f"margin-{side}"] = f"{margin * 25.4:.2f}mm"
		get_pdf(html, options, output=pdf)
	if not pdf.pages:
		frappe.throw(_("The supplier invoice spreadsheet has no visible data to print."))
	return get_file_data_from_writer(pdf)


def _print_ranges(sheet):
	if sheet.print_area:
		return [area.bounds for area in PrintArea.from_string(sheet.print_area).sorted()]
	return [range_boundaries(sheet.calculate_dimension())]


def _spreadsheet_table(sheet, formulas, bounds):
	left, top, right, bottom = bounds
	columns = _column_widths(sheet, left, right)
	visible_cols = set(columns)
	visible_rows = set(range(top, bottom + 1)) - {
		row for row, dimension in sheet.row_dimensions.items() if dimension.hidden
	}
	previous_rows = _previous_visible(visible_rows)
	previous_cols = _previous_visible(visible_cols)
	cell_range = {"min_row": top, "max_row": bottom, "min_col": left, "max_col": right}
	merged = {
		(area.min_row, area.min_col): (min(area.max_row, bottom), min(area.max_col, right))
		for area in sheet.merged_cells.ranges
		if area.min_row in visible_rows and area.min_col in visible_cols
	}
	covered = {
		(row, col)
		for (first_row, first_col), (last_row, last_col) in merged.items()
		for row in range(first_row, last_row + 1)
		for col in range(first_col, last_col + 1)
		if (row, col) != (first_row, first_col)
	}
	rows = []
	has_data = False
	has_borders = False
	formula_rows = formulas.iter_rows(**cell_range) if formulas is not None else iter(())
	for number, row in enumerate(sheet.iter_rows(**cell_range), start=top):
		formula_row = next(formula_rows, ())
		if number not in visible_rows:
			continue
		cells = []
		for col, cell in enumerate(row, start=left):
			if col not in visible_cols or (number, col) in covered:
				continue
			if cell.value is None and formula_row and formula_row[col - left].data_type == "f":
				frappe.throw(_("Save the spreadsheet with calculated formula values before uploading it."))
			has_data |= cell.value is not None
			end_row, end_col = merged.get((number, col), (number, col))
			value = _cell_text(cell)
			text = unescape(value).rstrip()
			font_width = NARROW_FONT_WIDTH if "narrow" in (cell.font.name or "").lower() else 1
			text_end = end_col
			if (number, col) not in merged and len(text) * font_width > columns[col] * 0.8:
				text_end = _extend_text_cell(row, number, col, left, covered, merged, visible_cols)
			alignment = _text_alignment(cell, overflow=text_end > end_col)
			spanned_rows = visible_rows.intersection(range(number, end_row + 1))
			spanned_cols = visible_cols.intersection(range(col, end_col + 1))
			borders = _cell_borders(
				sheet,
				cell,
				row[end_col - left],
				previous_rows.get(number),
				previous_cols.get(col),
				spanned_rows,
				spanned_cols,
			)
			style = _cell_style(cell, text, columns, col, text_end, borders, font_width, alignment)
			has_borders |= bool(borders)
			value_style = _text_style(value, columns, col, end_col, text_end)
			cells.append(
				f'<td rowspan="{len(spanned_rows)}" colspan="{len(spanned_cols)}" style="{style}">'
				f'<div class="cell-value" style="{value_style}">{_scaled_text(value, font_width, alignment)}</div></td>'
			)
		dimension = sheet.row_dimensions.get(number)
		height = f' style="height:{dimension.height:g}pt"' if dimension and dimension.height else ""
		rows.append(f"<tr{height}>{''.join(cells)}</tr>")
	if not has_data:
		return ""
	width_total = sum(columns.values())
	colgroup = "".join(f'<col style="width:{width / width_total:.5%}">' for width in columns.values())
	# Excel column widths use a nominal seven-pixel digit at 96 dpi. Preserve the
	# resulting print width when the workbook defines columns instead of stretching it.
	width_limit = (
		f"max-width:{width_total * EXCEL_COLUMN_CHARACTER_PT:g}pt" if sheet.column_dimensions else ""
	)
	grid = (
		""
		if has_borders
		else "table.data{border-top:1px solid #ddd;border-left:1px solid #ddd}"
		"table.data td{border-right:1px solid #ddd;border-bottom:1px solid #ddd}"
	)
	return (
		'<html><head><meta charset="utf-8"><style>'
		"body{margin:0;font:10pt sans-serif}table{width:100%;border-collapse:separate;border-spacing:0;table-layout:fixed}"
		"td{padding:0;vertical-align:middle;word-wrap:break-word;line-height:1.15}"
		".cell-value{position:relative;box-sizing:border-box;padding:0 2pt}"
		f"tr{{page-break-inside:avoid}}{grid}</style></head>"
		f'<body><div style="{width_limit}"><table class="data"><colgroup>{colgroup}</colgroup>'
		f'{"".join(rows)}</table></div></body></html>'
	)


def _text_style(value, columns, start, cell_end, text_end):
	styles = []
	if text_end > cell_end:
		cell_width = sum(columns.get(col, 0) for col in range(start, cell_end + 1))
		text_width = sum(columns.get(col, 0) for col in range(start, text_end + 1))
		styles.extend((f"width:{text_width / cell_width:.5%}", "z-index:1"))
	if value.startswith(" "):
		styles.append("white-space:pre-wrap")
	return ";".join(styles)


def _text_alignment(cell, *, overflow):
	alignment = cell.alignment.horizontal
	if alignment in ("left", "center", "right", "justify"):
		return alignment
	if cell.data_type == "n" and cell.value is not None and not overflow:
		return "right"
	return "left"


def _scaled_text(value, width, alignment):
	if width == 1 or not value:
		return value
	# Qt wraps text before scaling it. Give narrower text the matching line width
	# and anchor the correct edge so the original cell alignment is preserved.
	offset = {"center": 0.5, "right": 1}.get(alignment, 0)
	origin = alignment if alignment in ("center", "right") else "left"
	return (
		f'<div style="width:{1 / width:.5%};margin-left:{(1 - 1 / width) * offset:.5%};'
		f'-webkit-transform:scaleX({width:g});-webkit-transform-origin:{origin} center">{value}</div>'
	)


def _column_widths(sheet, left, right):
	widths = dict.fromkeys(range(left, right + 1), sheet.sheet_format.defaultColWidth or 8.43)
	for dimension in sheet.column_dimensions.values():
		for col in range(max(left, dimension.min), min(right, dimension.max) + 1):
			if dimension.hidden:
				widths.pop(col, None)
			else:
				widths[col] = max(dimension.width, 1)
	return widths


def _extend_text_cell(row, number, col, left, covered, merged, visible_cols):
	cell = row[col - left]
	if cell.alignment.wrap_text or cell.alignment.horizontal not in (
		None,
		"left",
		"general",
		"centerContinuous",
	):
		return col
	if _has_border(cell, "right"):
		return col
	end = col
	for next_col, next_cell in enumerate(row[col + 1 - left :], start=col + 1):
		if next_col not in visible_cols:
			continue
		coord = (number, next_col)
		if (
			next_cell.value is not None
			or coord in covered
			or coord in merged
			or _has_border(next_cell, "left")
		):
			break
		end = next_col
		if _has_border(next_cell, "right"):
			break
	return end


def _has_border(cell, side):
	return bool(getattr(getattr(cell.border, side), "style", None))


def _previous_visible(indices):
	ordered = sorted(indices)
	return dict(zip(ordered[1:], ordered[:-1], strict=True))


def _cell_borders(sheet, cell, end_cell, previous_row, previous_col, rows, cols):
	# Draw a shared edge once. Keeping borders inside each cell avoids Qt extending
	# a collapsed border into a wider merged cell on the next row.
	borders = {side for side in CELL_EDGES if _has_border(cell, side)}
	if _has_border(end_cell, "right"):
		borders.add("right")
	if (
		"top" in borders
		and previous_row
		and all(_has_border(sheet.cell(previous_row, col), "bottom") for col in cols)
	):
		borders.remove("top")
	if (
		"left" in borders
		and previous_col
		and all(_has_border(sheet.cell(row, previous_col), "right") for row in rows)
	):
		borders.remove("left")
	return borders


def _cell_style(cell, text, columns, start, end, borders, font_width, alignment):
	styles = [f"border-{side}:1px solid #222" for side in CELL_EDGES if side in borders]
	font_scale = 1
	if (
		text
		and not cell.alignment.wrap_text
		and not any(char.isspace() for char in text)
		and "<br>" not in text
	):
		capacity = sum(columns.get(col, 0) for col in range(start, end + 1)) * 0.8
		text_width = len(text) * font_width
		if capacity >= text_width * 0.8:
			font_scale = min(1, capacity / text_width)
			styles.append("white-space:nowrap")
	if cell.font.sz:
		font_size = cell.font.sz * font_scale
		styles.append(f"font-size:{min(max(font_size, 6), 26):g}pt")
	if cell.font.b:
		styles.append("font-weight:bold")
	if cell.font.i:
		styles.append("font-style:italic")
	styles.append(f"text-align:{alignment}")
	if cell.alignment.vertical in ("top", "center", "bottom"):
		vertical = "middle" if cell.alignment.vertical == "center" else cell.alignment.vertical
		styles.append(f"vertical-align:{vertical}")
	return ";".join(styles)


def _cell_text(cell):
	value = cell.value
	if value is None:
		return ""
	if isinstance(value, datetime) and value.time() == time():
		value = value.strftime("%d.%m.%Y")
	elif isinstance(value, date | time):
		value = value.isoformat()
	elif isinstance(value, int | float) and not isinstance(value, bool):
		fmt = cell.number_format.split(";", 1)[0].strip()
		decimals = re.fullmatch(r"[#,0]+\.(0{1,6})", fmt)
		if fmt.endswith("%"):
			value = f"{value * 100:g}%"
		elif decimals:
			value = fmt_money(value, precision=len(decimals[1]))
		elif isinstance(value, float) and value.is_integer():
			value = int(value)
	return escape(str(value)).replace("\n", "<br>")
