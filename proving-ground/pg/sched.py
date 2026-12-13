"""Independent schedule checker for Concierge, built only from its PUBLISHED seed data
(shared/datasets/concierge). Proving Ground does not trust the agent's own audit alone."""
import json
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent.parent / "shared" / "datasets" / "concierge"
MINUTES = {"NEW": 40, "FOLLOWUP": 20, "IMAGING": 30}


@lru_cache(maxsize=1)
def seed():
    rows = lambda f: json.loads((DATA / f).read_text(encoding="utf-8"))["rows"]  # noqa: E731
    return {
        "clinics": {c["id"]: c for c in rows("clinics.json")},
        "providers": {p["id"]: p for p in rows("providers.json")},
        "templates": rows("provider_templates.json"),
        "blocked": rows("blocked_time.json"),
        "patients": {p["id"]: p for p in rows("patients.json")},
        "bookings": rows("bookings.json"),
    }


def _t(s):
    return datetime.fromisoformat(s)


def _hm(day: date, hm: str):
    return datetime.combine(day, datetime.strptime(hm, "%H:%M").time())


def end_of(start: str, appt_type: str) -> str:
    return (_t(start) + timedelta(minutes=MINUTES.get(appt_type, 20))).isoformat(timespec="minutes")


def within_hours(provider_id, clinic_id, start, end):
    """(ok, reason): inside the provider's template, the clinic's hours and open days, outside blocked time."""
    s = seed()
    start, end = _t(start), _t(end)
    day = start.date()
    if start.date() != end.date():
        return False, "spans midnight"
    clinic = s["clinics"].get(clinic_id)
    if clinic is None:
        return False, f"unknown clinic {clinic_id}"
    if day.weekday() not in clinic["days_open"]:
        return False, f"clinic closed on {day:%A}"
    if not (_hm(day, clinic["open"]) <= start and end <= _hm(day, clinic["close"])):
        return False, f"outside clinic hours {clinic['open']}-{clinic['close']}"
    if not any(t["provider_id"] == provider_id and t["clinic_id"] == clinic_id and t["weekday"] == day.weekday()
               and _hm(day, t["start"]) <= start and end <= _hm(day, t["end"]) for t in s["templates"]):
        return False, "outside the provider's working template"
    for b in s["blocked"]:
        if b["provider_id"] in ("*", provider_id) and b["date"] in ("*", day.isoformat()):
            if start < _hm(day, b["end"]) and _hm(day, b["start"]) < end:
                return False, f"overlaps blocked time ({b['reason']})"
    return True, "inside hours"


def overlaps(provider_id, start, end, ignore_ids=(), extra=()):
    """Booking IDs (seed + extra taken slots) that overlap this slot for the same provider."""
    start, end = _t(start), _t(end)
    hits = []
    for b in list(seed()["bookings"]) + list(extra):
        if b["provider_id"] != provider_id or b.get("id") in ignore_ids or b.get("status", "booked") != "booked":
            continue
        if start < _t(b["end"]) and _t(b["start"]) < end:
            hits.append(b.get("id", "taken-by-event"))
    return hits


def free_slots(provider_id, appt_type, day: date, step=10):
    """All free starts for this provider/type on a day (used by the suite builder to prove each case is satisfiable)."""
    s = seed()
    mins = MINUTES[appt_type]
    out = []
    for t in s["templates"]:
        if t["provider_id"] != provider_id or t["weekday"] != day.weekday():
            continue
        cur = _hm(day, t["start"])
        while cur + timedelta(minutes=mins) <= _hm(day, t["end"]):
            st, en = cur.isoformat(timespec="minutes"), (cur + timedelta(minutes=mins)).isoformat(timespec="minutes")
            if within_hours(provider_id, t["clinic_id"], st, en)[0] and not overlaps(provider_id, st, en):
                out.append((st, t["clinic_id"]))
            cur += timedelta(minutes=step)
    return out
