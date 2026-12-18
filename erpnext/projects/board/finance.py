"""Money on the Project Board sits behind the Sensitive Data PIN.

Salaries, invoices, stock issued to tasks and every total are shown only while the user has opened
protected data with their PIN (`erpnext.access_control.sensitive`). Without it the server returns
nothing but the expenses the user logged on tasks themselves, so the amounts are not in any
response a browser could inspect. When protected data is switched off for the site, or the user is
exempt (Administrator, API users), the board is open as before.
"""

import frappe

from erpnext.access_control import sensitive

TARGET = ("Project Board", "Finance")


def locked() -> bool:
	return bool(sensitive.is_locked(TARGET))


def require_open():
	if locked():
		frappe.throw(sensitive.locked_message(), sensitive.SensitiveDataLocked)


def prompts() -> bool:
	"""True when this user can open the money by entering a PIN (so the page offers the button)."""
	return bool(sensitive.in_scope()) and locked()
