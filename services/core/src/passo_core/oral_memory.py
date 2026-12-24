"""CR-004 O8: ciò che resta tra una prova e l'altra, e il «Ripasso veloce» (OR22-OR23).

Alla chiusura resta una riga per ogni risultato scelto: titolo, esito, aiuto, domanda, strumenti e giorno, mai frasi.
Tutto il resto si calcola in lettura (domain/oral_memory.py): eliminare una prova ricalcola da sé. Senza la 0025 non
c'è niente di tutto questo.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

import psycopg

from passo_contracts.api import OralMemoryView
from passo_contracts.errors import ErrorCode

from . import learning, oral_evidence, oral_hint, oral_material, oral_review, profiles
from .domain import oral_memory as rules
from .errors import ApiError

MAX_QUICK = 3
COLUMNS = ("session_id, concept_id, subject, title, source_sha, day, first_status, after_status, autonomy, "
           "question_id, asks, tools, contested, has_excerpt, rule_version, created_at")


def ready(cur: psycopg.Cursor) -> bool:
    """La 0025 è applicata (e con lei le precedenti)."""
    if not (oral_hint.ready(cur) and oral_review.ready(cur)):
        return False
    cur.execute("SELECT to_regclass('app.oral_result') IS NOT NULL AS ready")
    row = cur.fetchone()
    return row is not None and bool(row["ready"])


def require(cur: psycopg.Cursor) -> None:
    if not ready(cur):
        raise ApiError(404, ErrorCode.NOT_FOUND)


def today() -> date:
    return learning.today().date()


def attempt_of(row: dict) -> rules.Attempt:
    return rules.Attempt(
        concept_id=row["concept_id"], title=row["title"], source_sha=row["source_sha"], day=row["day"],
        first=row["first_status"], after=row["after_status"], autonomy=row["autonomy"], asks=frozenset(row["asks"]),
        tools=frozenset(row["tools"]), contested=row["contested"], has_excerpt=row["has_excerpt"],
        rule_version=row["rule_version"])


def rows(cur: psycopg.Cursor, profile_id: UUID) -> dict[str, list[dict]]:
    """I risultati conservati del profilo, per punto, dal più vecchio."""
    cur.execute(f"SELECT {COLUMNS} FROM app.oral_result WHERE profile_id = %s ORDER BY day, created_at",  # noqa: S608
                (profile_id,))
    out: dict[str, list[dict]] = {}
    for r in cur.fetchall():
        out.setdefault(r["concept_id"], []).append(r)
    return out


def current(cur: psycopg.Cursor, session_id: UUID, day: date) -> dict[str, dict]:
    """I risultati di una prova aperta, nella stessa forma di quelli conservati."""
    meta = oral_material.meta(cur, session_id)
    if meta["grid_state"] != "CONFIRMED":
        return {}
    evidence = oral_evidence.current(cur, session_id, meta["grid_revision"])
    if not evidence:
        return {}
    concepts = {c["concept_id"]: c for c in oral_material.concepts(cur, session_id)}
    turns = oral_hint.turns(cur, session_id)
    cur.execute("SELECT id, question->'asks' AS asks FROM app.oral_turn WHERE session_id = %s", (session_id,))
    asked = {str(r["id"]): r["asks"] or [] for r in cur.fetchall()}
    helps = oral_hint.by_evidence(cur, session_id, evidence)
    tools = oral_hint.tools(cur, session_id)
    cur.execute("SELECT subject FROM app.oral_session WHERE id = %s", (session_id,))
    subject = cur.fetchone()["subject"]
    out = {}
    for p in oral_review._points(cur, session_id, evidence):
        mine = [e for e in evidence if e["concept_id"] == p.concept_id]
        latest = next((e for e in mine if e["follow_up"]), mine[0])
        answers = [str(t["turnId"]) for t in latest["turns"] if str(t["turnId"]) in turns]
        question = next((t for t in answers if turns[t]["question_id"]), None)
        body = concepts[p.concept_id]["body"]
        whole = [e["id"] for e in body.get("elements", []) if e.get("essential")] \
            + [r["id"] for r in body.get("relations", [])]
        said = bool(latest["student_quotes"])
        out[p.concept_id] = {
            "session_id": session_id, "concept_id": p.concept_id, "subject": subject, "title": p.title,
            "source_sha": concepts[p.concept_id]["refs"][0]["source_sha"], "day": day, "first_status": p.first,
            "after_status": p.after, "autonomy": helps.get(latest["id"]) if said else None,
            "question_id": turns[question]["question_id"] if question else None,
            "asks": (asked.get(question) if question else None) or whole, "tools": tools,
            "contested": p.contested, "has_excerpt": said, "rule_version": oral_evidence.RULE_VERSION}
    return out


def remember(cur: psycopg.Cursor, session_id: UUID, concept_ids: list[str]) -> None:
    """Alla chiusura, prima che testo e prove se ne vadano: solo i risultati scelti."""
    found = current(cur, session_id, today())
    cur.execute("SELECT household_id, profile_id FROM app.oral_session WHERE id = %s", (session_id,))
    s = cur.fetchone()
    for cid in concept_ids:
        r = found.get(cid)
        if r is None:
            continue
        cur.execute(
            "INSERT INTO app.oral_result (household_id, profile_id, session_id, concept_id, subject, title, "
            "source_sha, day, first_status, after_status, autonomy, question_id, asks, tools, contested, has_excerpt, "
            "rule_version) VALUES (%(household)s, %(profile)s, %(session_id)s, %(concept_id)s, %(subject)s, "
            "%(title)s, %(source_sha)s, %(day)s, %(first_status)s, %(after_status)s, %(autonomy)s, %(question_id)s, "
            "%(asks)s, %(tools)s, %(contested)s, %(has_excerpt)s, %(rule_version)s) "
            "ON CONFLICT (session_id, concept_id) DO NOTHING",
            r | {"household": s["household_id"], "profile": s["profile_id"]})


def forget(cur: psycopg.Cursor, session_id: UUID) -> None:
    """La prova si elimina: non resta memoria né condivisione."""
    if ready(cur):
        cur.execute("DELETE FROM app.oral_result WHERE session_id = %s", (session_id,))
        cur.execute("DELETE FROM app.oral_share WHERE session_id = %s", (session_id,))


def exam_day(cur: psycopg.Cursor, subject: str, day: date) -> date | None:
    """La prossima verifica di quella materia, se la data è nota."""
    cur.execute("SELECT min(due_date) AS d FROM app.commitment WHERE status = 'ACTIVE' AND kind = 'EXAM' "
                "AND due_kind = 'KNOWN' AND due_date > %s AND lower(btrim(subject)) = lower(btrim(%s))",
                (day, subject))
    return cur.fetchone()["d"]


def proposals(cur: psycopg.Cursor, profile_id: UUID, day: date) -> list[tuple[rules.Proposal, dict]]:
    """(proposta, ultimo risultato) per ogni punto da rivedere, dal più urgente."""
    out, exams = [], {}
    for history in rows(cur, profile_id).values():
        last = history[-1]
        if last["subject"] not in exams:
            exams[last["subject"]] = exam_day(cur, last["subject"], day)
        p = rules.propose([attempt_of(r) for r in history], exams[last["subject"]], day)
        if p:
            out.append((p, last))
    return sorted(out, key=lambda x: (x[0].due, x[0].title))


def quick_points(found: list[tuple[rules.Proposal, dict]], day: date) -> list[tuple[rules.Proposal, dict]]:
    """Fino a tre punti di una stessa materia tra quelli che tocca rivedere oggi."""
    due = [x for x in found if x[0].due <= day]
    return [x for x in due if x[1]["subject"] == due[0][1]["subject"]][:MAX_QUICK] if due else []


def view(cur: psycopg.Cursor, profile_id: UUID) -> OralMemoryView:
    profiles.get(cur, profile_id)
    day = today()
    found = proposals(cur, profile_id, day)
    quick = quick_points(found, day)
    return OralMemoryView.model_validate({
        "points": [{"conceptId": p.concept_id, "title": p.title, "subject": r["subject"], "sessionId": r["session_id"],
                    "why": p.why, "due": p.due, "dueNow": p.due <= day} for p, r in found],
        "quickSubject": quick[0][1]["subject"] if quick else None, "quick": [p.title for p, _ in quick]})


def notes(cur: psycopg.Cursor, session_id: UUID) -> list[dict]:
    """Per una prova aperta: le frasi sul progresso documentate rispetto alle prove di prima."""
    day = today()
    cur.execute("SELECT profile_id FROM app.oral_session WHERE id = %s", (session_id,))
    earlier = rows(cur, cur.fetchone()["profile_id"])
    out = []
    for cid, now in current(cur, session_id, day).items():
        history = [attempt_of(r) for r in earlier.get(cid, []) if r["session_id"] != session_id]
        text = rules.progress(history, attempt_of(now))
        if text:
            out.append({"conceptId": cid, "text": text})
    return out


def last_question(cur: psycopg.Cursor, session_id: UUID, concept_id: str) -> tuple[str | None, str | None]:
    """(domanda usata l'ultima volta, perché si ripassa) per la variante del «Ripasso veloce»."""
    cur.execute("SELECT profile_id FROM app.oral_session WHERE id = %s", (session_id,))
    day = today()
    profile_id = cur.fetchone()["profile_id"]
    history = rows(cur, profile_id).get(concept_id)
    if not history:
        return None, None
    used = next((r["question_id"] for r in reversed(history) if r["question_id"]), None)
    p = rules.propose([attempt_of(r) for r in history], None, day)
    return used, p.why if p else None
