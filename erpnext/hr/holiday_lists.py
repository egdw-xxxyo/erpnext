"""Holidays of every Holiday List, not only the one an employee or company points at.

A person's (or the company default) list covers the years it has rows for. A year it has no rows
for is taken from another Holiday List that spans that whole year (a "2027" list next to a "2026"
one), so a new year's list works without being made the default or merged into the old one.
Lists shorter than a year (a single month) never fill in a missing year.
"""

from datetime import date

import frappe


def lists_for(base) -> list[str]:
	"""`base` first, then the lists that fill the years `base` has no holidays for."""
	if not base:
		return []
	cache = getattr(frappe.local, "holiday_lists_for", None)
	if cache is None:
		cache = frappe.local.holiday_lists_for = {}
	if base in cache:
		return cache[base]

	years = {}
	for parent, year in frappe.db.sql(
		"select parent, year(holiday_date) from `tabHoliday` where parenttype = 'Holiday List' group by parent, year(holiday_date)"
	):
		years.setdefault(parent, set()).add(year)

	have = set(years.get(base, ()))
	out = [base]
	for row in frappe.get_all(
		"Holiday List",
		filters={"name": ["!=", base]},
		fields=["name", "from_date", "to_date"],
		order_by="from_date asc, name asc",
	):
		whole = {
			y
			for y in years.get(row.name, ())
			if y not in have and row.from_date <= date(y, 1, 1) and row.to_date >= date(y, 12, 31)
		}
		if whole:
			out.append(row.name)
			have |= whole

	cache[base] = out
	return out
