# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Ask for more room (phamos/phamos#2438, #2422 Decision 2).

Owners cannot grow their space themselves. They ask for a size with a reason; every Map Editor
gets a ToDo and one of them approves (the space grows in place) or declines (with a reason).
The requester gets a notification either way."""

import frappe
from frappe import _

from phamos.api import ophice_spaces

REQUEST_DOCTYPE = "Ophice Space Request"
REASON_LENGTH = 500


def _ophice():
	from phamos.api import ophice

	return ophice


def _row(request):
	return {
		"name": request.name,
		"space": request.space,
		"requested_by": request.requested_by,
		"full_name": ophice_spaces._full_name(request.requested_by),
		"width": request.width,
		"height": request.height,
		"reason": request.reason or "",
		"mine": request.requested_by == frappe.session.user,
	}


def _open_request(space):
	return frappe.db.get_value(REQUEST_DOCTYPE, {"space": space, "status": "Open"}, "name")


@frappe.whitelist(methods=["POST"])
def ask_for_room(space, width, height, reason=""):
	"""An owner asks for `width` × `height` tiles for their space. One open request per space."""
	_ophice()._require_user()
	user = frappe.session.user
	row = ophice_spaces.with_owners(space) if space else None
	if not row:
		frappe.throw(_("This space no longer exists."))
	if user not in (row.owners or []):
		frappe.throw(_("Only the space's owners can ask for more room."), frappe.PermissionError)
	width, height = frappe.utils.cint(width), frappe.utils.cint(height)
	if width < row.width or height < row.height or (width, height) == (row.width, row.height):
		frappe.throw(_("Ask for a size bigger than {0} × {1}.").format(int(row.width), int(row.height)))
	(_cmin, cmax), (_rmin, rmax) = _ophice().GRID_LIMITS
	if width > cmax or height > rmax:
		frappe.throw(_("A space can be at most {0} × {1}.").format(cmax, rmax))
	editors = ophice_spaces.map_editors()
	if not editors:
		frappe.throw(_("Nobody can decide on it yet: no one has the Ophice Map Editor role."))
	# One at a time per space, also when two owners ask at once.
	frappe.db.get_value(ophice_spaces.SPACE_DOCTYPE, space, "name", for_update=True)
	if _open_request(space):
		frappe.throw(_("There is already an open request for this space."))
	reason = (reason or "").strip()[:REASON_LENGTH]
	request = frappe.get_doc(
		{
			"doctype": REQUEST_DOCTYPE,
			"space": space,
			"requested_by": user,
			"width": width,
			"height": height,
			"reason": reason,
		}
	).insert(ignore_permissions=True)
	description = _("{0} asks for more room for the space {1}: {2} × {3} tiles (now {4} × {5}).").format(
		ophice_spaces._full_name(user), row.space_name, width, height, int(row.width), int(row.height)
	)
	if reason:
		description += " " + _("Reason: {0}").format(reason)
	for editor in editors:
		frappe.get_doc(
			{
				"doctype": "ToDo",
				"allocated_to": editor,
				"assigned_by": user,
				"reference_type": REQUEST_DOCTYPE,
				"reference_name": request.name,
				"description": description,
				"priority": "Medium",
			}
		).insert(ignore_permissions=True)
	return request.name


@frappe.whitelist()
def room_requests(space=None):
	"""Open requests: every one for Map Editors, those of my own spaces for owners."""
	ophice = _ophice()
	ophice._require_user()
	filters = {"status": "Open"}
	if space:
		filters["space"] = space
	rows = frappe.get_all(
		REQUEST_DOCTYPE,
		filters=filters,
		fields=["name", "space", "requested_by", "width", "height", "reason"],
		order_by="creation asc",
	)
	if not ophice.can_edit_map():
		mine = set(ophice_spaces.movable())
		rows = [r for r in rows if r.space in mine]
	return [_row(r) for r in rows]


def _close_todos(request):
	for name in frappe.get_all(
		"ToDo",
		filters={"reference_type": REQUEST_DOCTYPE, "reference_name": request, "status": "Open"},
		pluck="name",
	):
		todo = frappe.get_doc("ToDo", name)
		todo.status = "Closed"
		todo.save(ignore_permissions=True)


def _notify(request, subject, link=True):
	"""Tell the requester. Without `link` when the request is about to be deleted with its space
	(Frappe removes notifications of deleted documents)."""
	from frappe.desk.doctype.notification_log.notification_log import make_notification_logs

	notification = {"type": "Alert", "subject": subject, "from_user": frappe.session.user}
	if link:
		notification.update({"document_type": REQUEST_DOCTYPE, "document_name": request.name})
	make_notification_logs(frappe._dict(notification), [request.requested_by])


def on_space_trash(space):
	"""A space is deleted (OphiceSpace.on_trash, before Frappe checks links): its open requests are
	declined ("the space was removed"), their ToDos closed and the requesters told; then every
	request of the space goes with it."""
	for name in frappe.get_all(REQUEST_DOCTYPE, filters={"space": space.name}, pluck="name"):
		request = frappe.get_doc(REQUEST_DOCTYPE, name)
		if request.status == "Open":
			_close_todos(name)
			_notify(request, _("Your request for more room for {0} ended: the space was removed.").format(space.space_name), link=False)
		frappe.delete_doc(REQUEST_DOCTYPE, name, ignore_permissions=True, force=True)


@frappe.whitelist(methods=["POST"])
def decide_room_request(name, approve, reason=""):
	"""Map Editors: approve (the space grows in place, refused when the land is taken or off the
	map) or decline (with a reason). Closes every ToDo of the request and tells the requester."""
	ophice = _ophice()
	ophice._require_map_editor()
	request = frappe.get_doc(REQUEST_DOCTYPE, name, for_update=True)
	if request.status != "Open":
		frappe.throw(_("This request was already decided."))
	reason = (reason or "").strip()[:REASON_LENGTH]
	if frappe.utils.cint(approve):
		# Land is taken one at a time (claims and moves lock the same row, #2437). Locked before the
		# space is read: a move that was just saved is not overwritten with the old spot.
		ophice_spaces._lock_land()
	space = frappe.get_doc(ophice_spaces.SPACE_DOCTYPE, request.space, for_update=True)
	if frappe.utils.cint(approve):
		# Never smaller: a map editor may have grown the space since the request.
		width, height = max(request.width, int(space.width)), max(request.height, int(space.height))
		space.width, space.height = width, height
		# Overlap and the grid edge are checked by the space itself.
		try:
			space.save(ignore_permissions=True)
		except frappe.ValidationError as e:
			reason_text = frappe.utils.strip_html(str(e)) or _("The space doesn't fit here.")
			frappe.clear_messages()
			frappe.throw(
				_("{0} Move the space or grow the map first, then approve again.").format(reason_text),
				title=_("No room here"),
			)
		request.status = "Approved"
		subject = _("Your space {0} now has {1} × {2} tiles.").format(space.space_name, width, height)
	else:
		if not reason:
			frappe.throw(_("Give a reason for declining."))
		request.status = "Declined"
		subject = _("Your request for more room for {0} was declined: {1}").format(space.space_name, reason)
	request.decided_by = frappe.session.user
	request.decision_reason = reason
	request.save(ignore_permissions=True)
	_close_todos(request.name)
	_notify(request, subject)
	return request.status
