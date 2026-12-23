from __future__ import annotations
from datetime import datetime, timedelta, timezone
from typing import List, Tuple
import frappe
from frappe import _
from .caldav_read import CalDAVReadError, fetch_busy_intervals_from_sogo, get_user_calendar_email
from ..utils import get_site_timezone

def _now_utc() -> datetime:
    return datetime.now(timezone.utc)

def _round_to_15min(dt: datetime, direction: str = "up") -> datetime:
    """Round datetime to nearest 15-minute interval.
    
    Args:
        dt: datetime to round
        direction: "up" to round up, "down" to round down, "nearest" for nearest
    """
    # Get minutes and seconds
    minutes = dt.minute
    seconds = dt.second
    microseconds = dt.microsecond
    
    # Calculate remainder when divided by 15
    remainder = minutes % 15
    
    if direction == "up":
        # Round up to next 15-minute mark
        if remainder > 0 or seconds > 0 or microseconds > 0:
            add_minutes = 15 - remainder
            return dt.replace(second=0, microsecond=0) + timedelta(minutes=add_minutes)
        else:
            return dt.replace(second=0, microsecond=0)
    elif direction == "down":
        # Round down to previous 15-minute mark
        return dt.replace(second=0, microsecond=0) - timedelta(minutes=remainder)
    else:  # nearest
        # Round to nearest 15-minute mark
        if remainder < 8:
            return dt.replace(second=0, microsecond=0) - timedelta(minutes=remainder)
        else:
            add_minutes = 15 - remainder
            return dt.replace(second=0, microsecond=0) + timedelta(minutes=add_minutes)

def _work_window_utc(day_utc: datetime, start_hhmm="08:00", end_hhmm="18:00", tz_name=None) -> Tuple[datetime, datetime]:
    import pytz
    tz = pytz.timezone(tz_name or get_site_timezone())
    local = day_utc.astimezone(tz)
    sh, sm = map(int, start_hhmm.split(":"))
    eh, em = map(int, end_hhmm.split(":"))
    start_local = tz.localize(datetime(local.year, local.month, local.day, sh, sm, 0).replace(tzinfo=None))
    end_local   = tz.localize(datetime(local.year, local.month, local.day, eh, em, 0).replace(tzinfo=None))
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)

def _subtract_busy_from_window(busy: List[Tuple[datetime, datetime]], window: Tuple[datetime, datetime]) -> List[Tuple[datetime, datetime]]:
    free: List[Tuple[datetime, datetime]] = []
    cur = window[0]
    for s, e in busy:
        # clamp to the window
        s = max(s, window[0]); e = min(e, window[1])
        if e <= cur: 
            continue
        if s > cur:
            free.append((cur, s))
        cur = max(cur, e)
        if cur >= window[1]:
            break
    if cur < window[1]:
        free.append((cur, window[1]))
    return [x for x in free if x[1] > x[0]]


def _busy_intervals_of_mailbox(
        email_account: str, start_utc: datetime, end_utc: datetime
    ) -> List[Tuple[datetime, datetime]]:
    """Busy times of a mailbox's calendar, read with the session user's own login.

    There is deliberately no role check here: whoever the calendar is shared with in SOGo may see
    it, and nobody else, not even a System Manager.
    """
    calendar_email = frappe.db.get_value("Email Account", email_account, "email_id")
    if not calendar_email:
        frappe.throw(_("This Email Account has no email address."))
    try:
        return fetch_busy_intervals_from_sogo(
            calendar_email, get_user_calendar_email(frappe.session.user), start_utc, end_utc
        )
    except CalDAVReadError as e:
        # A bare exception reaches the browser without its text.
        frappe.throw(str(e), type(e))


@frappe.whitelist()
def free_slots_for_day(
        day: str,
        duration_minutes: int = 60,
        time_from: str | None = None,
        time_to: str | None = None,
        email_account: str | None = None,
    ) -> list[dict]:
    """Return up to five free slots for the given date using site/user timezone.

    Args:
        day: 'YYYY-MM-DD'
        duration_minutes: length of each proposed slot
        time_from/time_to: optional HH:MM strings delimiting search window; if missing, full day is used
        email_account: read this mailbox's calendar instead of my own. SOGo's sharing decides
            whether I may see it (#2478).
    """
    import pytz
    from frappe.utils import getdate

    duration = timedelta(minutes=int(duration_minutes))
    # User's timezone if set, otherwise site timezone
    user_tz = frappe.db.get_value("User", frappe.session.user, "time_zone")
    tzname = user_tz or get_site_timezone()
    tz = pytz.timezone(tzname)
    d = getdate(day)
    now_utc = datetime.now(timezone.utc)
    now_local = now_utc.astimezone(tz)
    is_today_local = (d.year, d.month, d.day) == (now_local.year, now_local.month, now_local.day)

    # Determine local window
    if not time_from:
        time_from = "07:00"
    if not time_to:
        time_to = "18:00"
    sh, sm = map(int, time_from.split(":"))
    eh, em = map(int, time_to.split(":"))
    
    # Round minutes to 15-minute intervals
    sm = (sm // 15) * 15
    em = (em // 15) * 15

    start_local = tz.localize(datetime(d.year, d.month, d.day, sh, sm, 0))
    end_local = tz.localize(datetime(d.year, d.month, d.day, eh, em, 0))
    # Protect against inverted range
    if end_local <= start_local:
        end_local = start_local + timedelta(minutes=int(duration_minutes))

    # Convert to UTC for querying
    day_start_utc = start_local.astimezone(timezone.utc)
    day_end_utc = end_local.astimezone(timezone.utc)

    if email_account:
        busy = _busy_intervals_of_mailbox(email_account, day_start_utc, day_end_utc)
    else:
        my_email = get_user_calendar_email(frappe.session.user)
        busy = fetch_busy_intervals_from_sogo(my_email, my_email, day_start_utc, day_end_utc)
    free_blocks = _subtract_busy_from_window(busy, (day_start_utc, day_end_utc))

    results: list[dict] = []
    # Offer in 15-minute increments; provide human labels in site/user tz
    for s, e in free_blocks:
        # If looking at today (in user's/site TZ), don't offer past times
        t = max(s, now_utc) if is_today_local else s
        
        # Round start time UP to next 15-minute interval
        t = _round_to_15min(t, direction="up")
        
        while t + duration <= e:
            local_start = t.astimezone(tz)
            local_end = (t + duration).astimezone(tz)
            label = f"{local_start.strftime('%a, %b %d')} — {local_start.strftime('%H:%M')}–{local_end.strftime('%H:%M')}"
            results.append({
                "start": t.isoformat(),
                "end": (t + duration).isoformat(),
                "start_local": local_start.strftime('%Y-%m-%d %H:%M:%S'),
                "end_local": local_end.strftime('%Y-%m-%d %H:%M:%S'),
                "label": label,
            })
            if len(results) >= 5:
                return results
            t += timedelta(minutes=15)
    return results

@frappe.whitelist()
def next_three_free_slots_me(duration_minutes: int = 60,
                             search_days: int = 14,
                             work_start: str = "08:00",
                             work_end: str = "18:00",
                             tz_name: str | None = None):
    """
    Look only at the current user's SOGo calendar.
    Return up to 3 soonest slots: [{"start": ISO, "end": ISO}]
    """
    return next_three_free_slots_for_user(
        frappe.session.user,
        duration_minutes=duration_minutes,
        search_days=search_days,
        work_start=work_start,
        work_end=work_end,
        tz_name=tz_name,
    )


def next_three_free_slots_for_user(user_id: str,
                                   duration_minutes: int = 60,
                                   search_days: int = 14,
                                   work_start: str = "08:00",
                                   work_end: str = "18:00",
                                   tz_name: str | None = None):
    """Return the next three free slots from the selected user's SOGo calendar."""
    import pytz

    if not user_id:
        frappe.throw("A calendar user is required to fetch appointment slots.")

    tz_name = (
        tz_name
        or frappe.db.get_value("User", user_id, "time_zone")
        or get_site_timezone()
    )
    tz = pytz.timezone(tz_name)
    now_utc = _now_utc()
    duration = timedelta(minutes=int(duration_minutes))
    results = []
    calendar_email = get_user_calendar_email(user_id)

    for day_offset in range(search_days):
        day_start_utc, day_end_utc = _work_window_utc(now_utc + timedelta(days=day_offset),
                                                      work_start, work_end, tz_name)
        busy = fetch_busy_intervals_from_sogo(calendar_email, calendar_email, day_start_utc, day_end_utc)
        # merge is already done in the fetcher; just subtract
        free_blocks = _subtract_busy_from_window(busy, (day_start_utc, day_end_utc))

        for s, e in free_blocks:
            # don't offer times already passed today
            t = max(s, now_utc) if day_offset == 0 else s
            
            # Round start time UP to next 15-minute interval
            t = _round_to_15min(t, direction="up")
            
            while t + duration <= e:
                local_start = t.astimezone(tz)
                local_end = (t + duration).astimezone(tz)
                results.append({
                    "start": t.isoformat(),
                    "end": (t + duration).isoformat(),
                    "start_local": local_start.strftime("%Y-%m-%d %H:%M:%S"),
                    "end_local": local_end.strftime("%Y-%m-%d %H:%M:%S"),
                    "label": (
                        f"{local_start.strftime('%a, %b %d')} — "
                        f"{local_start.strftime('%H:%M')}–{local_end.strftime('%H:%M')}"
                    ),
                })
                if len(results) >= 3:
                    return results
                t += timedelta(minutes=15)

    return results
