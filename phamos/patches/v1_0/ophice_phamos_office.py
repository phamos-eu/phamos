# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Spaces on the Ophice map (phamos/phamos#2436): today's map becomes the space "phamos office".

It covers the whole grid, is owned by every user with the Ophice Map Editor role, and every
existing area is put into it. The map looks exactly as before.
"""

from phamos.api.ophice_spaces import ensure_office


def execute():
	ensure_office()
