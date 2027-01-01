# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Size classes (#2569): how big a project is, by the number of people who will work in the system.

The class is worked out from Implementation Configuration.number_of_users and never stored, so its borders can move
without touching old records.
"""

from frappe.utils import cint

# Largest number of users of each class, smallest class first; more than the last one is LARGE.
SIZE_CLASSES = ((10, "up to 10"), (50, "11 to 50"))
LARGE = "over 50"


def size_class(number):
	"""The size class of `number` users, or None when the number is not known (empty or 0)."""
	number = cint(number)
	if number < 1:
		return None
	return next((name for largest, name in SIZE_CLASSES if number <= largest), LARGE)
