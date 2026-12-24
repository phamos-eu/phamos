# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The fitting timesheet where I stand on the Ophice map (phamos/phamos#2493).

An area or a space may name the Project its people book their time on; the "Today" menu offers it
while I stand there. Nothing here starts a timer.

Which place has which project is not part of the map data, which guests get too: the page asks for
the place it stands in, and only people who may see project names get an answer.
"""

import frappe
from frappe import _

from phamos.api import ophice, ophice_access, ophice_spaces, personal_timer

FIELD = "timesheet_project"


def sees_projects():
	"""The same people as in the timer's start form: everyone with an active Employee. And whoever may
	read Projects, for a map editor without one."""
	return bool(personal_timer._my_employee() or frappe.has_permission("Project", "read"))


@frappe.whitelist()
def project_of_place(area=None, space=None, last=None):
	"""The project of the area I stand in, or of the space when I stand on its open floor.

	`last`: the project I last started a timer with in this area; only my browser knows it.
	Returns {own, fitting}: `own` is what is set on this very area or space (for the dialogs),
	`fitting` what the "Today" menu offers, both {project, project_name} or None. None instead of the
	answer for someone who sees no projects, or may not enter the area.
	"""
	ophice._require_user()
	if not sees_projects():
		return None
	area = ophice._stored_access(area)
	if area and not ophice_access.may_enter(area, frappe.session.user):
		return None
	space = _space(area.space if area else space)
	own = (area or space or {}).get(FIELD)
	return {
		"own": _named(own),
		"fitting": _first_open(
			lambda: area and area.get(FIELD),
			lambda: space and space.get(FIELD),
			lambda: space and _implementation_project(space),
			lambda: last,
		),
	}


@frappe.whitelist()
def find_projects(txt=""):
	"""Open projects to pick from, for whoever sets one on an area or a space."""
	ophice._require_user()
	return personal_timer.search_timer_projects(txt) if sees_projects() else []


@frappe.whitelist(methods=["POST"])
def set_space_project(space, project=""):
	"""Set or remove ("") the project of a space: its owners and map editors, as for its background."""
	ophice._require_user()
	current = _space(space)
	if not current:
		frappe.throw(_("This space no longer exists."))
	if current.name not in ophice_spaces.movable():
		frappe.throw(_("Only the space's owners can set its timesheet project."), frappe.PermissionError)
	frappe.db.set_value(ophice_spaces.SPACE_DOCTYPE, current.name, FIELD, clean_project(project, current.get(FIELD)))


def clean_project(project, keep=None):
	"""What to store for `project` (None for none): an open one, picked by someone who sees projects.
	The stored one (`keep`) may have been closed since; saving the area again must not fail over it."""
	project = (project or "").strip()
	if project == (keep or ""):
		return keep or None
	if not sees_projects():
		frappe.throw(_("Only people with an active Employee can pick a project."), frappe.PermissionError)
	if project and not _open(project):
		frappe.throw(_("Please pick an open project."))
	return project or None


def _space(name):
	if not name:
		return None
	return frappe.db.get_value(
		ophice_spaces.SPACE_DOCTYPE, name, ["name", "space_type", "link_name", FIELD], as_dict=True
	)


def _named(project):
	if not project:
		return None
	return {"project": project, "project_name": frappe.db.get_value("Project", project, "project_name") or project}


def _open(project):
	"""{project, project_name} of an open project, else None: nobody can book on a closed one."""
	rows = personal_timer._project_rows([str(project)]) if project else []
	return {"project": rows[0].name, "project_name": rows[0].project_name or rows[0].name} if rows else None


def _first_open(*sources):
	for source in sources:
		found = _open(source())
		if found:
			return found
	return None


def _implementation_project(space):
	"""The project of the space's Implementation. With several open ones, the one I booked on last:
	a guess would put the time on the wrong one."""
	if space.space_type != "Implementation" or not space.link_name:
		return None
	projects = frappe.get_all(
		"Project", filters={"custom_implementation": space.link_name, "status": "Open"}, pluck="name"
	)
	if len(projects) < 2:
		return projects[0] if projects else None
	employee = personal_timer._my_employee()
	booked = employee and frappe.get_all(
		personal_timer.DOCTYPE,
		filters={"employee": employee.name, "project": ("in", projects), "docstatus": ("<", 2)},
		order_by="creation desc",
		limit=1,
		pluck="project",
	)
	return booked[0] if booked else None
