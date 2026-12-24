from __future__ import annotations
import base64, requests
import frappe
from frappe.utils.password import get_decrypted_password

NO_PASSWORD = "No DAV app password is configured for {0}"

class CalDAVError(frappe.ValidationError): pass

class CalendarUnavailable(CalDAVError):
    """A calendar could not be read; `reason` is what the calendar pages act on (#2479)."""
    reason = "down"

class CalendarNotConnected(CalendarUnavailable):
    """No DAV password for the viewer, or Mailcow no longer accepts it."""
    reason = "not_connected"

class CalendarSlow(CalendarUnavailable):
    reason = "slow"

class CalendarNotShared(CalendarUnavailable):
    """The owner doesn't share this calendar with the viewer in SOGo (#2480)."""
    reason = "not_shared"

class SharingRefused(CalendarUnavailable):
    """SOGo did not carry out a change of a calendar's sharing (#2480)."""
    reason = "refused"

class SharingUnclear(CalendarSlow):
    """SOGo may or may not have carried out a change of a calendar's sharing: its answer never came (#2481)."""
    reason = "unclear"

class AppointmentChanged(CalDAVError):
    """Someone changed, moved or deleted the appointment since it was read; nothing was written (#2483)."""
    http_status_code = 409

def settings():
    s = frappe.get_single("Mailcow Settings")
    return s

def organizer_email() -> str | None:
    if frappe.session.user == "Administrator":
        frappe.throw("You're logged in as Administrator; cannot determine organizer email.")
    else:
        return frappe.session.user

def dav_password(email: str) -> str | None:
    rows = frappe.db.get_all("Mailcow DAV Password", filters={"user": email}, pluck="name")
    if not rows:
        return None
    dav_doc = rows[0]
    return get_decrypted_password(
        doctype="Mailcow DAV Password",
        name=dav_doc,
        fieldname="dav_password",
    )

def _auth(email, pw):
    token = base64.b64encode(f"{email}:{pw}".encode()).decode()
    return {"Authorization": f"Basic {token}"}

def calendar_item_url(base_url: str, email: str, uid: str) -> str:
    base = base_url.rstrip("/")
    return f"{base}/SOGo/dav/{email}/Calendar/personal/{uid}.ics"

def calendar_email(acting_user_id: str | None) -> str:
    """Mailbox of the calendar owner: the given user, else the session user."""
    email = None
    if acting_user_id:
        email = frappe.db.get_value("User", acting_user_id, "email") or acting_user_id
    if not email:
        email = organizer_email()
    if not email:
        raise CalDAVError("Could not determine the calendar owner email.")
    return email

def get_ics(uid: str, acting_user_id: str) -> str | None:
    """The calendar object as it is in the owner's calendar now; None when there is none."""
    email = calendar_email(acting_user_id)
    pw = dav_password(email)
    if not pw:
        raise CalDAVError(frappe._(NO_PASSWORD).format(email))
    r = requests.get(calendar_item_url(settings().base_url, email, uid), auth=(email, pw), timeout=15)
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        raise CalDAVError(f"SOGo calendar read failed ({r.status_code})")
    r.encoding = "utf-8"  # without a charset in the answer, requests would guess Latin-1
    return r.text

def put_ics(uid: str, ics: str, acting_user_id: str, create_only: bool = False):
    """Create or update a calendar object.

    `create_only` sends `If-None-Match: *`, so SOGo refuses to overwrite an existing object with
    the same UID. Use it only for the first push of a UID this system generated; updates must
    go without it, or SOGo answers 412 and the change never arrives (#1558).
    """
    s = settings()
    email = calendar_email(acting_user_id)
    pw = dav_password(email)
    if not pw:
        raise CalDAVError(frappe._(NO_PASSWORD).format(email))
    url = calendar_item_url(s.base_url, email, uid)
    headers = {"Content-Type": "text/calendar"}
    if create_only:
        headers["If-None-Match"] = "*"
    r = requests.put(
        url, data=ics.encode("utf-8"),
        headers=headers,
        auth=(email, pw),
        timeout=30
    )
    if r.status_code not in (200, 201, 204):
        raise CalDAVError(f"SOGo calendar update failed ({r.status_code}): {r.text[:500]}")
    return {"uid": uid, "calendar_user": acting_user_id, "email": email}

def delete_ics(uid: str, acting_user_id: str | None = None):
    """Delete a calendar object from the owner's calendar (not the session user's, #1558)."""
    s = settings()
    email = calendar_email(acting_user_id)
    pw = dav_password(email)
    if not pw: return
    url = calendar_item_url(s.base_url, email, uid)
    r = requests.delete(url, auth=(email, pw), timeout=15)
    # ignore 404; log other failures
    if r.status_code not in (200, 204, 404):
        frappe.log_error(f"{r.status_code} {r.text}", "CalDAV DELETE")
