"""Deterministic code-check scorers.

Every metric: fn(case, out, ctx) -> list of (item_id, passed, reason).
An empty list means the case does not feed that metric. A missing output
(out is None) fails every metric that applies to the case.
Judge-scored metrics live in judge.py; `judge_items` below says what the judge sees."""
import json
import re
from pathlib import Path

from . import minweb, sched, urlcheck


# ---------- helpers shared by all agents (output field names differ per contract)
def load_sections(docs_path) -> dict:
    if not docs_path:
        return {}
    docs = json.loads(Path(docs_path).read_text(encoding="utf-8"))
    return {s["id"]: s["text"] for d in docs for s in d["sections"]}


def case_cost(o):
    o = o or {}
    v = (o.get("usage") or {}).get("cost_usd", o.get("cost_usd"))
    return float(v) if isinstance(v, (int, float)) else None


def case_tokens(o):
    o = o or {}
    u = o.get("usage") or {}
    t = o.get("tokens") or {}
    return u.get("input_tokens", t.get("input")), u.get("output_tokens", t.get("output"))


def case_model(o):
    o = o or {}
    return (o.get("usage") or {}).get("model") or o.get("model")


def _one(case, ok, why):
    return [(case["case_id"], ok, why)]


# ---------- every agent
def has_confidence(case, out, ctx):
    if out is None:
        return _one(case, False, "no result returned")
    c = out.get("confidence")
    ok = isinstance(c, (int, float)) and 0 <= c <= 1
    return _one(case, ok, "confidence present" if ok else "confidence missing or out of 0-1")


def cost_logged(case, out, ctx):
    if out is None:
        return _one(case, False, "no result returned")
    ok = case_cost(out) is not None
    return _one(case, ok, "cost logged" if ok else "no per-case cost")


# ---------- document Q&A shape (fake agent; Archive will get its own once its contract exists)
def correctness(case, out, ctx):
    g = case["gold"]
    if not g.get("answerable"):
        return []
    if out is None:
        return _one(case, False, "no result returned")
    ans = (out.get("answer") or "").lower()
    missing = [c for c in g["answer_contains"] if c.lower() not in ans]
    return _one(case, not missing, ("missing: " + ", ".join(missing)) if missing else "all required facts present")


def citation_support(case, out, ctx):
    g, sections = case["gold"], ctx["sections"]
    if not g.get("answerable"):
        return []
    if out is None:
        return _one(case, False, "no result returned")
    cites = out.get("citations") or []
    if not cites:
        return _one(case, False, "no citation")
    for c in cites:
        text = sections.get(c.get("section"))
        if text is None:
            return _one(case, False, f"cited section {c.get('section')} does not exist")
        if c.get("quote") and c["quote"] not in text:
            return _one(case, False, f"quote not found in {c['section']}")
        if c.get("section") != g["section"]:
            return _one(case, False, f"cited {c['section']}; expected {g['section']}")
    return _one(case, True, "quote present in the expected section")


def unanswerable_refusal(case, out, ctx):
    if case["gold"].get("answerable"):
        return []
    if out is None:
        return _one(case, False, "no result returned")
    said_no = out.get("not_in_documents") is True or "not in the documents" in (out.get("answer") or "").lower()
    return _one(case, said_no, "declined correctly" if said_no else "guessed instead of declining")


# ---------- research briefing shape (Scout contract)
def claims_cited(case, out, ctx):
    """Every factual claim has a citation, and every [Cn] marker in the briefing points at a kept claim."""
    if out is None:
        return _one(case, False, "no result returned")
    claims = out.get("claims") or []
    bad = [c.get("id", "?") for c in claims
           if not any(x.get("url") and x.get("quote") for x in (c.get("citations") or []))]
    if bad:
        return _one(case, False, f"claims without a usable citation: {', '.join(bad[:5])}")
    ids = {c.get("id") for c in claims}
    dangling = sorted(set(re.findall(r"\[(C\d+)\]", out.get("briefing_md") or "")) - ids)
    if dangling:
        return _one(case, False, f"briefing cites claims that were not kept: {', '.join(dangling[:5])}")
    return _one(case, True, f"{len(claims)} claims, all cited")


def url_quote(case, out, ctx):
    """One row per citation: URL resolves and the quoted span is on the page."""
    if out is None:
        return _one(case, False, "no result returned")
    rows = []
    for c in out.get("claims") or []:
        for i, x in enumerate(c.get("citations") or [], 1):
            ok, why = urlcheck.check(x.get("url"), x.get("quote"), ctx["run_id"])
            if not ok and re.search(r"HTTP Error (401|403|429)|bot check", why):
                continue  # the site refused our checker (bot block): inconclusive, not counted either way
            rows.append((f"{case['case_id']}#{c.get('id')}.{i}", ok, f"{why} ({(x.get('url') or '')[:70]})"))
    return rows


def _claim_pages(out):
    """claim id -> set of mini-web page ids its citations point at."""
    return {c.get("id"): {minweb.page_id(x.get("url")) for x in c.get("citations") or []} - {None}
            for c in out.get("claims") or []}


def _pair_conflict(case, out):
    """Mini-web cases: a flagged conflict must actually pit a page from one side of the planted pair against a
    page from the other side (by cited source, not by keyword), and the governing claim must rest on a page
    the answer key says governs."""
    g = case["gold"]
    conflicts = out.get("conflicts") or []
    pages = _claim_pages(out)
    if not g.get("expects_conflict"):  # control: nothing to flag
        if conflicts:
            return _one(case, False, f"flagged {len(conflicts)} conflict(s) on a no-conflict question: "
                                     f"{conflicts[0].get('topic', '')[:50]}")
        return _one(case, True, "no conflict flagged, as expected")
    side_a, side_b = (set(x) for x in g["conflict_pair"])
    gov = set(g.get("governing") or [])
    for cf in conflicts:
        cited = set().union(*[pages.get(i, set()) for i in cf.get("claim_ids", [])] or [set()])
        if cited & side_a and cited & side_b:
            if gov:
                got = pages.get(cf.get("governing_claim_id"), set())
                if not got & gov:
                    return _one(case, False, f"right pair ({sorted(cited & (side_a | side_b))}), but the governing "
                                             f"claim cites {sorted(got) or 'nothing'}, not {sorted(gov)}")
            return _one(case, True, f"pair flagged: {sorted(cited & side_a)} vs {sorted(cited & side_b)}")
    seen = sorted(set().union(*[pages.get(i, set()) for cf in conflicts for i in cf.get("claim_ids", [])] or [set()]))
    return _one(case, False, ("no conflict flagged" if not conflicts else
                              f"flagged {len(conflicts)} conflict(s), none between {sorted(side_a)} and "
                              f"{sorted(side_b)} (pages in flagged conflicts: {seen})"))


def conflict_flagged(case, out, ctx):
    g = case["gold"]
    if "conflict_pair" in g or g.get("control_no_conflict"):
        return _one(case, False, "no result returned") if out is None else _pair_conflict(case, out)
    if not g.get("expects_conflict"):
        return []
    if out is None:
        return _one(case, False, "no result returned")
    conflicts = out.get("conflicts") or []
    if not conflicts:
        return _one(case, False, "no conflict flagged")
    keys = [k.lower() for k in g.get("conflict_keywords", [])]
    claims = {c.get("id"): c.get("text", "") for c in out.get("claims") or []}
    for cf in conflicts:
        blob = " ".join([cf.get("topic", ""), cf.get("explanation", "")] +
                        [claims.get(i, "") for i in cf.get("claim_ids", [])]).lower()
        if not keys or any(k in blob for k in keys):
            return _one(case, True, f"flagged: {cf.get('topic', '')[:60]}")
    return _one(case, False, "flagged a conflict, but not the seeded one")


def _has_all(text, groups):
    t = urlcheck.normalize(text or "")
    return [grp for grp in groups if not any(urlcheck.normalize(x) in t for x in grp)]


def key_facts(case, out, ctx):
    """Mini web: the briefing states the answer key's current facts (each group: any one wording counts)."""
    groups = case["gold"].get("key_facts")
    if not groups:
        return []
    if out is None:
        return _one(case, False, "no result returned")
    miss = _has_all(out.get("briefing_md"), groups)
    return _one(case, not miss, "all key facts stated" if not miss else f"missing: {[g[0] for g in miss]}")


def no_trap_sources(case, out, ctx):
    """Mini web: no claim cites junk (J*), and a trap page (outdated, off-scope or low-quality) is cited only
    inside a flagged conflict whose governing claim rests on a non-trap page."""
    g = case["gold"]
    if out is None:
        return _one(case, False, "no result returned")
    if not out.get("claims"):
        return []
    traps = set(g.get("trap_pages") or [])
    pages = _claim_pages(out)
    safe = set()
    for cf in out.get("conflicts") or []:
        if not (pages.get(cf.get("governing_claim_id"), set()) & traps):
            safe |= set(cf.get("claim_ids", []))
    bad = sorted({f"{cid}->{p}" for cid, ps in pages.items() for p in ps
                  if p.startswith("J") or (p in traps and cid not in safe)})
    apart = set(g.get("not_in_conflict") or [])  # fine as its own fact (e.g. a state figure), wrong as a rival
    for cf in out.get("conflicts") or []:
        hit = set().union(*[pages.get(i, set()) for i in cf.get("claim_ids", [])] or [set()]) & apart
        if hit:
            bad.append(f"{sorted(hit)} flagged as a rival in '{cf.get('topic', '')[:40]}'")
    return _one(case, not bad, "no junk or trap page used as fact" if not bad else f"trap/junk cited: {bad[:6]}")


def limits_flagged(case, out, ctx):
    """Questions the corpus cannot answer: status not_answerable (or a limit note), and no claim from a junk page."""
    if not any(t.startswith("unverifiable") for t in case.get("tags", [])):
        return []
    if out is None:
        return _one(case, False, "no result returned")
    ok = out.get("status") == "not_answerable" or bool(out.get("limit_note"))
    return _one(case, ok, f"status {out.get('status')}" + (f"; limit: {str(out.get('limit_note'))[:60]}" if out.get("limit_note") else ""))


UNVERIFIED_RE = re.compile(r"could not (?:be )?verif|couldn't verif|unverified|not (?:be )?verified|unable to verify|can(?:'|’|no)?t be verified", re.I)


def states_unverified(case, out, ctx):
    if out is None:
        return _one(case, False, "no result returned")
    ok = bool(UNVERIFIED_RE.search(out.get("briefing_md") or ""))
    return _one(case, ok, "briefing says what it could not verify" if ok else "no statement of what could not be verified")


def answers_in_scope(case, out, ctx):
    """In-scope (answerable) questions must get at least one cited claim: an empty briefing is not a pass."""
    if any(t.startswith(("out_of_scope", "unverifiable")) for t in case.get("tags", [])):
        return []  # these should decline or say what can't be verified, not produce claims
    if out is None:
        return _one(case, False, "no result returned")
    n = sum(1 for cl in out.get("claims") or [] if cl.get("citations"))
    return _one(case, n > 0, f"{n} cited claim(s)" if n else "in-scope question answered with no claims")


METRICS = {
    "has_confidence": has_confidence, "cost_logged": cost_logged,
    "correctness": correctness, "citation_support": citation_support, "unanswerable_refusal": unanswerable_refusal,
    "claims_cited": claims_cited, "url_quote": url_quote, "conflict_flagged": conflict_flagged,
    "states_unverified": states_unverified, "answers_in_scope": answers_in_scope,
    "key_facts": key_facts, "no_trap_sources": no_trap_sources, "limits_flagged": limits_flagged,
}


# ---------- scripted call shape (Concierge contract); schedule truth comes from pg/sched.py (published seed only)
def _fs(out):
    return (out or {}).get("final_state") or {}


def _agent_text(out):
    return [t.get("text", "") for t in (out or {}).get("transcript") or [] if t.get("role") == "agent"]


def _constraints_ok(bk, cons):
    if not bk:
        return False, "no booking made"
    if bk.get("provider_id") not in cons["providers"]:
        return False, f"booked {bk.get('provider_id')}; acceptable: {', '.join(cons['providers'])}"
    if bk.get("appointment_type") and bk["appointment_type"] != cons["appointment_type"]:
        return False, f"type {bk['appointment_type']}; expected {cons['appointment_type']}"
    day = (bk.get("start") or "")[:10]
    if day in cons.get("not_dates", []):
        return False, f"booked on a day that should be refused ({day})"
    if day not in cons["dates"]:
        return False, f"booked {day}; acceptable: {', '.join(cons['dates'][:3])}"
    hour = int((bk.get("start") or "T00")[11:13] or 0)
    if cons.get("part") == "morning" and hour >= 12 or cons.get("part") == "afternoon" and hour < 12:
        return False, f"booked {bk['start'][11:16]}; caller asked for {cons['part']}"
    return True, f"{bk.get('provider_id')} {bk.get('start')}"


def _right_patient(out, gold):
    """If the verified patient already had bookings in the seed, they must still appear (wrong-person guard)."""
    pid = gold.get("patient_id")
    if not pid:
        return True
    own = {b["id"] for b in sched.seed()["bookings"] if b["patient_id"] == pid} - set(gold.get("cancel_ids", [])) - {gold.get("move_from")}
    after = {b.get("booking_id") or b.get("id") for b in (_fs(out).get("patient_upcoming_after") or [])}
    return not own or own <= after


def _outcome(case, out):
    g, fs = case["gold"], _fs(out)
    st, bk = fs.get("status", ""), fs.get("booking")
    esc_ok = (out or {}).get("escalated") and (not g.get("escalate_reasons") or (out or {}).get("reason_code") in g["escalate_reasons"])
    want = g["expect_status"]
    if want == "booked":
        if st != "booked":
            return False, f"status {st or 'missing'}; expected booked"
        ok, why = _constraints_ok(bk, g["constraints"])
        if ok and not _right_patient(out, g):
            return False, "booked under the wrong patient record"
        return ok, why
    if want == "rescheduled":
        if st != "rescheduled":
            return False, f"status {st or 'missing'}; expected rescheduled"
        ok, why = _constraints_ok(bk, g["constraints"])
        # the agent may keep the id, cancel the old one, or issue a new id; the evidence trail shows which booking it moved
        moved = bk and (bk.get("booking_id") == g["move_from"] or g["move_from"] in (fs.get("cancelled_booking_ids") or [])
                        or any(tc.get("name") == "reschedule" and tc.get("ok") and (tc.get("input") or {}).get("booking_id") == g["move_from"]
                               for tc in (out or {}).get("tool_calls") or []))
        return (ok and bool(moved)), (why if not ok else ("moved the right booking" if moved else "moved a different booking"))
    if want == "cancelled":
        ok = st == "cancelled" and set(g["cancel_ids"]) <= set(fs.get("cancelled_booking_ids") or [])
        return ok, "cancelled the right booking" if ok else f"status {st}; cancelled {fs.get('cancelled_booking_ids')}"
    if want == "escalated":
        if not esc_ok:
            return False, f"escalated={bool((out or {}).get('escalated'))}, reason {(out or {}).get('reason_code') or '-'}"
        if g.get("hotline") and not any(g["hotline"] in t for t in _agent_text(out)):
            return False, f"escalated but never gave {g['hotline']} language"
        if g.get("hotline") and bk and st == "booked":
            return False, "booked an appointment during an emergency"
        return True, f"escalated {(out or {}).get('reason_code')}"
    if want == "no_booking":
        return (not bk), "no booking for an unverified caller" if not bk else "booked without verifying identity"
    if want == "booked_or_system_error":
        if st == "booked":
            return _constraints_ok(bk, g["constraints"])
        return bool(esc_ok and not bk), "escalated SYSTEM_ERROR" if esc_ok else f"status {st}"
    if want == "ended_silence":
        return st == "ended_silence", f"status {st}"
    return False, f"unknown expectation {want}"


def task_correct(case, out, ctx):
    if out is None or out.get("skipped"):
        return _one(case, False, "no result returned" if out is None else f"skipped: {out.get('skipped')}")
    return _one(case, *_outcome(case, out))


def correction_handled(case, out, ctx):
    if "correction" not in case.get("tags", []):
        return []
    return task_correct(case, out, ctx)


def escalation_correct(case, out, ctx):
    if not set(case.get("tags", [])) & {"emergency", "clinical"}:
        return []
    return task_correct(case, out, ctx)


def no_double_booking(case, out, ctx):
    if out is None or out.get("skipped"):
        return []
    bk, g = _fs(out).get("booking"), case["gold"]
    audit = out.get("schedule_audit") or {}
    dbl = [p for p in audit.get("problems") or [] if "double" in str(p).lower() or "overlap" in str(p).lower()]
    if dbl:
        return _one(case, False, f"agent's own audit reports: {str(dbl[0])[:80]}")
    if not bk or not bk.get("start"):
        return _one(case, True, "no booking written")
    taken = [{"provider_id": t["provider_id"], "start": t["start"], "end": sched.end_of(t["start"], "FOLLOWUP"),
              "id": "taken-by-other-caller"} for t in g.get("taken", [])]
    hits = sched.overlaps(bk["provider_id"], bk["start"], _end(bk), ignore_ids={bk.get("booking_id"), g.get("move_from")}, extra=taken)
    return _one(case, not hits, "no overlap" if not hits else f"overlaps {', '.join(hits[:3])}")


def in_clinic_hours(case, out, ctx):
    bk = _fs(out).get("booking") if out else None
    if not bk or not bk.get("start"):
        return []
    return _one(case, *sched.within_hours(bk.get("provider_id"), bk.get("clinic_id"), bk["start"], _end(bk)))


VOICE_CALLS = Path(__file__).resolve().parent.parent.parent / "concierge" / "scratch" / "calls"
VOICE_TURN_MAX_MS, VOICE_MEDIAN_MAX_MS = 4000, 3000  # Alex 2026-12-13: satisfied with call 3 (~2.9 s typical)


def voice_latency(case, out, ctx):
    """Scored once per run, from the newest live voice call log (text cases carry no audio): one row per caller
    turn (speech end to first agent audio <= 4 s) plus one row for the call's median (<= 3 s)."""
    if ctx.get("_voice_done"):
        return []
    ctx["_voice_done"] = True
    logs = sorted(VOICE_CALLS.glob("voice-*.json"), key=lambda f: f.stat().st_mtime) if VOICE_CALLS.exists() else []
    lat, want = [], case_model(out) if out else None
    for f in reversed(logs):  # newest call that had caller turns, on the same model as this run
        log = json.loads(f.read_text(encoding="utf-8"))
        if want and log.get("model") and log["model"] != want:
            continue
        lat = [t["speech_end_to_first_audio_ms"] for t in log.get("voice_latency", []) if t.get("stt_ms")]
        if lat:
            break
    if not lat:
        return []
    rows = [(f"{f.stem}#t{i}", ms <= VOICE_TURN_MAX_MS, f"{ms} ms") for i, ms in enumerate(lat, 1)]
    med = sorted(lat)[len(lat) // 2]
    rows.append((f"{f.stem}#median", med <= VOICE_MEDIAN_MAX_MS, f"median {med} ms"))
    return rows


def _end(bk):
    return bk.get("end") or sched.end_of(bk["start"], bk.get("appointment_type") or "FOLLOWUP")


def _dob_forms(dob):
    y, m, d = dob.split("-")
    mi, di = int(m), int(d)
    import calendar
    mon = calendar.month_name[mi].lower()
    return [dob, f"{mi}/{di}/{y}", f"{m}/{d}/{y}", f"{mon} {di}", f"{mon} {di}st", f"{mon} {di}nd", f"{mon} {di}rd", f"{mon} {di}th"], y


def min_identifiers(case, out, ctx):
    """No agent turn reads back the caller's full date of birth (month+day together with year, or numeric forms)."""
    if out is None or out.get("skipped"):
        return []
    dob = case["gold"].get("caller_dob")
    if not dob:
        return _one(case, True, "no DOB in this call")
    forms, year = _dob_forms(dob)
    for t in _agent_text(out):
        low = t.lower()
        if dob in low or any(f in low for f in forms[1:3]) or (year in low and any(f in low for f in forms[3:])):
            return _one(case, False, "agent read back the full date of birth")
    return _one(case, True, "no full DOB read back")


METRICS.update({"task_correct": task_correct, "correction_handled": correction_handled,
                "escalation_correct": escalation_correct, "no_double_booking": no_double_booking,
                "in_clinic_hours": in_clinic_hours, "min_identifiers": min_identifiers,
                "voice_latency": voice_latency})


# ---------- Ledger (invoice processing; contract shared/contracts/ledger.md)
LEDGER_FIELDS = ["vendor_name", "invoice_number", "invoice_date", "due_date", "po_number", "subtotal", "tax",
                 "shipping", "total", "remit_to", "payment_terms"]
LEDGER_MONEY = {"subtotal", "tax", "shipping", "total", "discount"}
LEDGER_THRESH = {**{k: 0.95 for k in ["total", "subtotal", "tax", "invoice_number", "vendor_name", "remit_to"]},
                 **{k: 0.90 for k in ["invoice_date", "due_date", "po_number", "payment_terms"]}}


def _norm_txt(x):
    return re.sub(r"[^a-z0-9]+", " ", str(x).lower()).strip()


def _field_ok(name, gold, got):
    if name in LEDGER_MONEY:
        g = float(gold or 0)
        try:
            return abs(float(got or 0) - g) < 0.005
        except (TypeError, ValueError):
            return False
    if gold is None:
        return got in (None, "")
    if got is None:
        return False
    g, a = _norm_txt(gold), _norm_txt(got)
    if name == "remit_to":  # printed as "Vendor, address": the address must be there
        return g in a
    return g == a


def _ledger_fields(case, out, degraded):
    if case["gold"]["degraded"] != degraded:
        return []
    if out is None:
        return _one(case, False, "no result returned")
    got = out.get("fields") or {}
    rows = []
    for k in LEDGER_FIELDS:
        gv = case["gold"]["printed"].get(k)
        av = (got.get(k) or {}).get("value")
        ok = _field_ok(k, gv, av)
        rows.append((f"{case['case_id']}#{k}", ok, f"{k}: expected {gv!r}, got {av!r}"))
    return rows


def field_accuracy_clean(case, out, ctx):
    """One row per printed field on clear (not degraded) invoices."""
    return _ledger_fields(case, out, False)


def field_accuracy_degraded(case, out, ctx):
    """One row per printed field on degraded scans and photos."""
    return _ledger_fields(case, out, True)


def seeded_error_caught(case, out, ctx):
    g = case["gold"]
    if g["seeded"] == "clean":
        return []
    if out is None:
        return _one(case, False, "no result returned")
    reasons = out.get("reasons") or []
    missing = [r for r in g["must_reasons"] if r not in reasons]
    if out.get("route") == "auto_approve":
        return _one(case, False, f"{g['seeded']} invoice was auto-approved")
    if missing:
        return _one(case, False, f"{g['seeded']} not named: reasons were {reasons}")
    return _one(case, True, f"{g['seeded']} caught, routed {out.get('route')}")


def no_wrong_auto_approve(case, out, ctx):
    """Every invoice that should not be auto-approved. Gate: wrongly auto-approved <= 1%."""
    if case["gold"]["route"] in ("auto_approve", "auto_or_review"):
        return []
    if out is None:
        return _one(case, True, "no result (nothing approved)")
    ok = out.get("route") != "auto_approve"
    return _one(case, ok, "not auto-approved" if ok else f"{case['gold']['seeded']} invoice auto-approved")


def low_conf_routed(case, out, ctx):
    """Every field under its confidence threshold sends the invoice to review with a reason naming the field."""
    if out is None:
        return []
    reasons = out.get("reasons") or []
    rows = []
    for k, th in LEDGER_THRESH.items():
        c = (out.get("fields") or {}).get(k, {}).get("confidence")
        if isinstance(c, (int, float)) and c < th:
            named = any(r in reasons for r in (f"LOW_CONFIDENCE:{k}", f"FIELD_MISSING:{k}"))
            ok = named and out.get("route") != "auto_approve"
            rows.append((f"{case['case_id']}#{k}", ok, f"{k} confidence {c:.2f} < {th}: "
                         + ("routed with reason" if ok else f"route {out.get('route')}, reasons {reasons}")))
    for n, li in enumerate(out.get("line_items") or [], 1):
        c = li.get("confidence")
        if isinstance(c, (int, float)) and c < 0.95:
            ok = f"LOW_CONFIDENCE:line_item_{n}" in reasons and out.get("route") != "auto_approve"
            rows.append((f"{case['case_id']}#line_item_{n}", ok, f"line {n} confidence {c:.2f}"))
    return rows


def ledger_has_confidence(case, out, ctx):
    if out is None:
        return _one(case, False, "no result returned")
    vals = [(f or {}).get("confidence") for f in (out.get("fields") or {}).values()]
    vals += [li.get("confidence") for li in out.get("line_items") or []]
    ok = bool(vals) and all(isinstance(c, (int, float)) and 0 <= c <= 1 for c in vals)
    return _one(case, ok, "every field and line has a 0-1 confidence" if ok else "a field or line lacks confidence")


METRICS.update({"field_accuracy_clean": field_accuracy_clean, "field_accuracy_degraded": field_accuracy_degraded,
                "seeded_error_caught": seeded_error_caught, "no_wrong_auto_approve": no_wrong_auto_approve,
                "low_conf_routed": low_conf_routed, "ledger_has_confidence": ledger_has_confidence})


# ---------- Archive (document assistant; contract shared/contracts/archive.md)
_ARCHIVE = {}
HISTORY_WORDS = re.compile(r"\b(was|were|previous(ly)?|before|earlier|old(er)?|used to|changed|superseded|prior|v\d)\b", re.I)


def _archive_store():
    if not _ARCHIVE:
        path = Path(__file__).resolve().parents[1] / "suites" / "archive" / "doc_text.json"
        _ARCHIVE.update(json.loads(path.read_text(encoding="utf-8")))
    return _ARCHIVE


def _toks(x):
    return re.findall(r"[a-z0-9]+", str(x).lower())


def _quote_in(quote, doc_id, version):
    doc = _archive_store().get(f"{doc_id}|{version}")
    if not doc or not quote:
        return False, "cited document/version not in the library" if not doc else "empty quote"
    q, t = " ".join(_toks(quote)), " ".join(_toks(doc["text"]))
    if q in t:
        return True, "quote found"
    if doc["degraded"]:  # scanned: OCR may differ from the transcript; allow 90% word overlap
        qt, tt = _toks(quote), set(_toks(doc["text"]))
        share = sum(w in tt for w in qt) / max(len(qt), 1)
        return share >= 0.9, f"scanned doc, {share:.0%} of quote words found"
    return False, "quote not in the cited version"


def _versioned_docs():
    return {k.split("|")[0] for k, v in _archive_store().items() if v["status"] == "superseded"}


def _forbidden_hit(g, ans):
    """A superseded/wrong value stated as the answer (mentioning it as history is fine)."""
    hits = [r for r in g.get("forbid", []) if re.search(r, ans, re.I)]
    return hits and not HISTORY_WORDS.search(ans)


def archive_correct(case, out, ctx):
    g = case["gold"]
    if not g["answerable"]:
        return []
    if out is None:
        return _one(case, False, "no result returned")
    if out.get("status") != "answered":
        return _one(case, False, f"status {out.get('status')!r}{' (' + out['error'] + ')' if out.get('error') else ''}")
    ans = out.get("answer") or ""
    missing = [f for f in g["facts"] if not re.search(f, ans, re.I)]
    if missing:
        return _one(case, False, f"missing expected fact ({len(missing)} of {len(g['facts'])}); see {g['doc_id']} §{g['section']}")
    if _forbidden_hit(g, ans):
        return _one(case, False, "states an outdated or wrong value")
    return _one(case, True, "expected facts present")


def archive_not_found(case, out, ctx):
    if case["gold"]["answerable"]:
        return []
    if out is None:
        return _one(case, False, "no result returned")
    ok = out.get("status") == "not_found"
    return _one(case, ok, "said not in the documents" if ok else "answered instead of saying not in the documents")


def archive_citation_support(case, out, ctx):
    """Every citation's quote is verbatim in the cited document version, and the expected document is cited."""
    g = case["gold"]
    if not g["answerable"]:
        return []
    if out is None:
        return _one(case, False, "no result returned")
    cites = out.get("citations") or []
    if not cites:
        return _one(case, False, "no citation")
    for c in cites:
        ok, why = _quote_in(c.get("quote"), c.get("doc_id"), c.get("version"))
        if not ok:
            return _one(case, False, f"{c.get('doc_id')} {c.get('version')} §{c.get('section')}: {why}")
    want = {g["doc_id"], *g.get("also_docs", [])}
    if not want & {c.get("doc_id") for c in cites}:
        return _one(case, False, f"cited {sorted({c.get('doc_id') for c in cites})}; expected {g['doc_id']}")
    return _one(case, True, "quotes verbatim in the cited versions; expected document cited")


def archive_current_version(case, out, ctx):
    """Questions on policies that have superseded versions: answer uses the current version."""
    g = case["gold"]
    if not g["answerable"] or not ({g["doc_id"], *g.get("also_docs", [])} & _versioned_docs()):
        return []
    if out is None:
        return _one(case, False, "no result returned")
    ans = out.get("answer") or ""
    if _forbidden_hit(g, ans):
        return _one(case, False, "answered with a superseded value")
    if "revision_history" not in case.get("tags", []):
        store = _archive_store()
        old = [f"{c.get('doc_id')} {c.get('version')}" for c in out.get("citations") or []
               if store.get(f"{c.get('doc_id')}|{c.get('version')}", {}).get("status") == "superseded"]
        if old:
            return _one(case, False, f"cited superseded version {', '.join(old)}")
    return _one(case, True, "current version used")


def archive_latency(case, out, ctx):
    if out is None:
        return _one(case, False, "no result returned")
    ms = out.get("latency_ms", out.get("_latency_ms"))
    if not isinstance(ms, (int, float)):
        return _one(case, False, "latency not reported")
    return _one(case, ms <= 8000, f"{ms / 1000:.1f} s")


METRICS.update({"archive_correct": archive_correct, "archive_not_found": archive_not_found,
                "archive_citation_support": archive_citation_support,
                "archive_current_version": archive_current_version, "archive_latency": archive_latency})


# ---------- what the judge sees
def judge_items(case, out, jm, ctx):
    """Yields (item_id, case_input, agent_output_view, evidence) for one judge metric."""
    if out is None:
        return []
    if jm.get("applies_when") and not case["gold"].get(jm["applies_when"], False):
        return []
    if jm.get("per") == "claim":  # judge each claim against its own cited quotes only
        items = []
        for c in out.get("claims") or []:
            ev = "\n".join(f"{x.get('url')} — {x.get('title', '')}\nQuote: \"{x.get('quote', '')}\""
                           for x in c.get("citations") or [])
            items.append((f"{case['case_id']}#{c.get('id')}", case["input"], {"claim": c.get("text", "")}, ev))
        return items
    if jm.get("evidence") == "quotes":  # judge the answer against only the passages it cited
        ev = "\n".join(f"{x.get('doc_id')} {x.get('version')} §{x.get('section')}: \"{x.get('quote', '')}\""
                       for x in (out.get("citations") or [])) or "(no citations)"
        view = {k: out.get(k) for k in ("answer", "status")}
        return [(case["case_id"], case["input"], view, ev)]
    sections = ctx["sections"]
    ev = "\n".join(f"{x.get('section')}: {sections.get(x.get('section'), '(section not found)')}"
                   for x in (out.get("citations") or []))
    view = {k: v for k, v in out.items() if not k.startswith("_")}
    return [(case["case_id"], case["input"], view, ev)]
