"""CR-004 O5: «Interrogami» e «Aiutami a ripetere». Domande del tutor, domande saltate e indizi (OR13-OR15).

Le regole sono in domain/oral_ask.py. La domanda del tutor è un turno TUTOR senza segmenti: non entra mai nel
confronto. Chi chiama ha già bloccato la prova (aperta) e controllato che sia della famiglia.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from passo_contracts.api import OralHintPut, OralHintRequest, OralNext
from passo_contracts.errors import ErrorCode

from . import oral_evidence, oral_hint, oral_material, oral_memory, oral_review
from .domain import oral_ask as rules
from .errors import ApiError

MAX_QUESTIONS = 40
QUESTION_FIELDS = ("id", "text", "given", "variant", "asks")


def ready(cur: psycopg.Cursor) -> bool:
    return oral_hint.ready(cur) and oral_review.ready(cur)


def require(cur: psycopg.Cursor) -> None:
    if not ready(cur):
        raise ApiError(404, ErrorCode.NOT_FOUND)


def _no(message: str) -> ApiError:
    return ApiError(409, ErrorCode.ORAL_QUESTION, message)


def _no_hint(message: str) -> ApiError:
    return ApiError(409, ErrorCode.ORAL_HINT, message)


def _session(cur: psycopg.Cursor, session_id: UUID) -> dict:
    cur.execute("SELECT household_id, subject, topic, mode, state FROM app.oral_session WHERE id = %s", (session_id,))
    return cur.fetchone()


def _concepts(cur: psycopg.Cursor, session_id: UUID) -> dict[str, dict]:
    """I punti confermati e non esclusi, con pagina e passo di una fonte ancora disponibile."""
    meta = oral_material.meta(cur, session_id)
    if meta["grid_state"] != "CONFIRMED":
        return {}
    sources, pasted = oral_material.chosen(cur, session_id), meta["pasted_text"]
    out = {}
    for c in oral_material.concepts(cur, session_id):
        if c["excluded"]:
            continue
        ref = next((r for r in c["refs"] if oral_material.ref_available(r, sources, pasted)), None)
        page = None if ref is None or ref["source_id"] == oral_material.PASTED \
            else ref.get("printed_number") or ref["page_index"] + 1
        out[c["concept_id"]] = {"body": c["body"], "page": page, "quote": ref["quote"] if ref else None,
                                "number": c["ord"] + 1}
    return out


def _points(cur: psycopg.Cursor, session_id: UUID, concepts: dict) -> list:
    """I punti con il loro esito. Vuoto finché la risposta non è stata confrontata."""
    if not concepts:
        return []
    rows = oral_evidence.current(cur, session_id, oral_material.meta(cur, session_id)["grid_revision"])
    return [p for p in oral_review._points(cur, session_id, rows) if p.concept_id in concepts]


def _answers(turns: dict[str, dict]) -> dict[str, dict]:
    return {str(t["question_turn_id"]): t for t in turns.values() if t["question_turn_id"]}


def _history(turns: dict[str, dict]) -> list[rules.Asked]:
    answers = _answers(turns)
    out = []
    for tid, t in turns.items():
        if not t["concept_id"]:
            continue
        if t["role"] == "TUTOR":
            a = answers.get(tid)
            out.append(rules.Asked(t["concept_id"], t["question_id"], t["skipped"],
                                   bool(a and a["state"] == "CONFIRMED")))
        elif not t["question_turn_id"] and t["state"] == "CONFIRMED":  # «Ripeti» senza domanda del tutor (O4)
            out.append(rules.Asked(t["concept_id"], t["question_id"], answered=True))
    return out


def _guided(hints: list[dict]) -> set[str]:
    return {h["concept_id"] for h in hints if h["level"] >= rules.MAX_LEVEL}


def _options(concepts: dict, points: list) -> dict[str, list[dict]]:
    return {p.concept_id: rules.questions(concepts[p.concept_id]["body"], p.concept_id, concepts[p.concept_id]["page"])
            for p in points}


def _pending(turns: dict[str, dict]) -> tuple[str, dict] | None:
    answered = {tid for tid, a in _answers(turns).items() if a["state"] == "CONFIRMED"}
    open_ = [(tid, t) for tid, t in turns.items() if t["role"] == "TUTOR" and not t["skipped"] and tid not in answered]
    return open_[-1] if open_ else None


# --- domande ----------------------------------------------------------------------------------------------------------


def _insert(cur: psycopg.Cursor, household_id: UUID, session_id: UUID, request_id: UUID, concept_id: str | None,
            question: dict) -> None:
    cur.execute("SELECT coalesce(max(ord), 0) AS last, count(*) FILTER (WHERE role = 'TUTOR') AS n "
                "FROM app.oral_turn WHERE session_id = %s", (session_id,))
    row = cur.fetchone()
    if row["n"] >= MAX_QUESTIONS:
        raise ApiError(409, ErrorCode.ORAL_LIMIT, "Troppe domande in questa prova")
    cur.execute("INSERT INTO app.oral_turn (id, household_id, session_id, ord, role, state, concept_id, question, "
                "request_id) VALUES (%s, %s, %s, %s, 'TUTOR', 'CLOSED', %s, %s, %s)",
                (uuid4(), household_id, session_id, row["last"] + 1, concept_id, Jsonb(question), request_id))


def next_question(cur: psycopg.Cursor, session_id: UUID, body: OralNext) -> bool:
    """Una domanda per turno. True se ne è nata una. Ripetere la richiesta non ne crea un'altra."""
    turns = oral_hint.turns(cur, session_id)
    old = next((t for t in turns.values() if t["request_id"] == body.request_id), None)
    if old:
        if body.concept_id not in (None, old["concept_id"]):
            raise ApiError(409, ErrorCode.IDEMPOTENCY_KEY_REUSED, "ID già usato per un'altra domanda")
        return False
    students = [t for t in turns.values() if t["role"] == "STUDENT"]
    if any(t["state"] != "CONFIRMED" for t in students):
        raise ApiError(409, ErrorCode.ORAL_TURN_OPEN, "Finisci e conferma prima la risposta")
    s = _session(cur, session_id)
    pending = _pending(turns)
    if pending and body.concept_id in (None, pending[1]["concept_id"]):
        return False  # la domanda c'è già: si aspetta «Ho finito»
    concepts = _concepts(cur, session_id)
    if s["mode"] == "QUICK":
        return _quick(cur, session_id, s, concepts, turns, pending, body)
    if not students and body.concept_id is None:
        if s["mode"] != "ASK":
            raise _no("Prima ripeti quello che sai: poi ti faccio una domanda")
        hidden = [e for c in concepts.values() for e in c["body"].get("elements", [])]
        question = rules.open_question(s["subject"], s["topic"], hidden)
        _insert(cur, s["household_id"], session_id, body.request_id, None, question | {"why": rules.OPEN_WHY})
        return True
    points = _points(cur, session_id, concepts)
    if not points:
        raise ApiError(409, ErrorCode.ORAL_COMPARE, "Prima confronta la tua risposta con il materiale")
    history, options = _history(turns), _options(concepts, points)
    if body.concept_id is None:
        choice = rules.choose(points, options, history, _guided(oral_hint.rows(cur, session_id)))
        if choice is None:
            return False
    else:
        point = next((p for p in points if p.concept_id == body.concept_id), None)
        if point is None:
            raise _no("Questo punto non è tra quelli da confrontare")
        choice = rules.choose_point(point, options[point.concept_id], history)
    if pending:  # lo studente ha scelto un altro punto: quella in attesa si salta
        cur.execute("UPDATE app.oral_turn SET skipped = true WHERE id = %s", (pending[0],))
    asked = choice.question | {"why": choice.why}
    _insert(cur, s["household_id"], session_id, body.request_id, choice.concept_id, asked)
    return True


def _quick_left(concepts: dict, turns: dict[str, dict]) -> list[str]:
    """I punti del ripasso veloce non ancora chiesti, finché le domande sono meno di tre."""
    asked = [t["concept_id"] for t in turns.values() if t["role"] == "TUTOR"]
    return [] if len(asked) >= oral_memory.MAX_QUICK else [c for c in concepts if c not in asked]


def _quick(cur: psycopg.Cursor, session_id: UUID, s: dict, concepts: dict, turns: dict, pending,
           body: OralNext) -> bool:
    """Una domanda per punto, con una variante diversa da quella dell'ultima volta."""
    if pending:
        return False
    left = _quick_left(concepts, turns)
    if not left or (body.concept_id is not None and body.concept_id not in left):
        return False
    cid = body.concept_id or left[0]
    used, why = oral_memory.last_question(cur, session_id, cid)
    page = concepts[cid]["page"]
    question = next((q for q in rules.questions(concepts[cid]["body"], cid, page) if q["id"] != used), None)
    if question is None:
        where = f" di pagina {page}" if page else ""
        question = {"id": f"v-{cid}"[:60], "text": f"C'è un punto{where} da riprendere: che cosa ricordi?",
                    "given": [], "variant": 0, "asks": []}
    _insert(cur, s["household_id"], session_id, body.request_id, cid, question | {"why": why or "Ripasso di oggi."})
    return True


def skip(cur: psycopg.Cursor, session_id: UUID, turn_id: UUID) -> bool:
    """«Salta»: nessun errore, e la domanda non torna subito. Una risposta non confermata se ne va."""
    turns = oral_hint.turns(cur, session_id)
    t = turns[str(turn_id)]
    if t["role"] != "TUTOR":
        raise _no("Si salta solo una domanda")
    if t["skipped"]:
        return False
    if t["concept_id"] is None:
        raise _no("Questa è la domanda di partenza: rispondi come viene, oppure chiudi")
    answer = _answers(turns).get(str(turn_id))
    if answer:
        if answer["state"] == "CONFIRMED":
            raise _no("A questa domanda hai già risposto")
        cur.execute("DELETE FROM app.oral_turn WHERE id = %s", (answer["id"],))  # i segmenti seguono (cascade)
    cur.execute("UPDATE app.oral_turn SET skipped = true WHERE id = %s", (turn_id,))
    return True


def answer_to(cur: psycopg.Cursor, session_id: UUID, question_turn_id: UUID) -> tuple[str | None, dict | None]:
    """Il punto e la domanda da salvare con il turno che risponde. La domanda aperta non va al confronto."""
    require(cur)
    cur.execute("SELECT concept_id, question, skipped FROM app.oral_turn WHERE id = %s AND session_id = %s "
                "AND role = 'TUTOR'", (question_turn_id, session_id))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if row["skipped"]:
        raise _no("Questa domanda è stata saltata")
    cur.execute("SELECT 1 FROM app.oral_turn WHERE question_turn_id = %s", (question_turn_id,))
    if cur.fetchone():
        raise _no("A questa domanda c'è già una risposta")
    if row["concept_id"] is None:
        return None, None
    return row["concept_id"], {k: row["question"][k] for k in QUESTION_FIELDS}


# --- indizi -----------------------------------------------------------------------------------------------------------


def _ladder(concept: dict) -> list[dict]:
    return rules.ladder(concept["body"], concept["page"], concept["quote"])


def _hint_turn(turns: dict[str, dict], turn_id: UUID) -> tuple[str, dict]:
    """Dove si segna l'indizio: la domanda, se il turno ne ha una."""
    tid = str(turn_id)
    if turns[tid]["role"] == "STUDENT" and turns[tid]["question_turn_id"]:
        tid = str(turns[tid]["question_turn_id"])
    return tid, turns[tid]


def request_hint(cur: psycopg.Cursor, session_id: UUID, turn_id: UUID, body: OralHintRequest) -> bool:
    """L'indizio successivo per quel punto. Stesso requestId: lo stesso indizio, non uno in più."""
    turns = oral_hint.turns(cur, session_id)
    tid, t = _hint_turn(turns, turn_id)
    hints = oral_hint.rows(cur, session_id)
    old = next((h for h in hints if h["request_id"] == body.request_id), None)
    if old:
        if (str(old["turn_id"]), old["concept_id"]) != (tid, body.concept_id):
            raise ApiError(409, ErrorCode.IDEMPOTENCY_KEY_REUSED, "ID già usato per un altro indizio")
        return False
    s = _session(cur, session_id)
    if t["role"] == "TUTOR":
        if t["skipped"] or t["concept_id"] is None:
            raise _no_hint("Per questa domanda non ci sono indizi")
        answer = _answers(turns).get(tid)
        if answer and answer["state"] == "CONFIRMED":
            raise _no_hint("A questa domanda hai già risposto")
    else:
        if s["mode"] != "COACH":
            raise _no_hint("Qui ti ascolto e basta: niente indizi")
        if t["state"] == "CONFIRMED":
            raise _no_hint("Questa risposta è già confermata")
    if t["concept_id"] not in (None, body.concept_id):
        raise _no_hint("Questo indizio è di un altro punto")
    concept = _concepts(cur, session_id).get(body.concept_id)
    if concept is None:
        raise _no_hint("Per gli indizi servono i punti confermati")
    ladder = _ladder(concept)
    level = 1 + sum(1 for h in hints if h["concept_id"] == body.concept_id)
    if level > len(ladder):
        raise ApiError(409, ErrorCode.ORAL_LIMIT, "Non ci sono altri indizi per questo punto")
    hint = ladder[level - 1]
    cur.execute("INSERT INTO app.oral_hint (id, household_id, session_id, turn_id, concept_id, level, reveals, body, "
                "request_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (uuid4(), s["household_id"], session_id, tid, body.concept_id, level, hint["reveals"], hint["text"],
                 body.request_id))
    return True


def put_hint(cur: psycopg.Cursor, session_id: UUID, turn_id: UUID, hint_id: UUID, body: OralHintPut) -> bool:
    """Apertura e uso dichiarato. Si cambia solo ciò che la richiesta nomina."""
    tid, _ = _hint_turn(oral_hint.turns(cur, session_id), turn_id)
    hint = next((h for h in oral_hint.rows(cur, session_id) if h["id"] == hint_id and str(h["turn_id"]) == tid), None)
    if hint is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    used = body.used if "used" in body.model_fields_set else hint["used"]
    opened = hint["opened_at"] is not None or bool(body.opened) or used is not None
    if used == hint["used"] and opened == (hint["opened_at"] is not None):
        return False
    cur.execute("UPDATE app.oral_hint SET used = %s, opened_at = CASE WHEN %s THEN coalesce(opened_at, now()) END "
                "WHERE id = %s", (used, opened, hint_id))
    return True


# --- vista ------------------------------------------------------------------------------------------------------------


def following(cur: psycopg.Cursor, session_id: UUID) -> dict | None:
    """La «prossima domanda» del riscontro, con le stesse regole delle domande."""
    concepts = _concepts(cur, session_id)
    points = _points(cur, session_id, concepts)
    choice = rules.choose(points, _options(concepts, points), _history(oral_hint.turns(cur, session_id)),
                          _guided(oral_hint.rows(cur, session_id)))
    if choice is None:
        return None
    point = next(p for p in points if p.concept_id == choice.concept_id)
    return {"conceptId": choice.concept_id, "questionText": choice.question["text"], "reason": point.latest}


def view_fields(cur: psycopg.Cursor, session_id: UUID, is_open: bool) -> dict:
    hints = oral_hint.rows(cur, session_id)
    out = {"hints": [{"id": h["id"], "turnId": h["turn_id"], "conceptId": h["concept_id"], "level": h["level"],
                      "text": h["body"], "reveals": h["reveals"], "opened": h["opened_at"] is not None,
                      "used": h["used"]} for h in hints]}
    if not is_open:
        return out
    concepts = _concepts(cur, session_id)
    out["hintPoints"] = [{"conceptId": cid, "label": rules.safe_label(c["body"], c["page"], c["number"]),
                          "levels": len(_ladder(c))} for cid, c in concepts.items()]
    turns = oral_hint.turns(cur, session_id)
    pending, points = _pending(turns), _points(cur, session_id, concepts)
    history = _history(turns)
    if _session(cur, session_id)["mode"] == "QUICK":
        finished = pending is None and not _quick_left(concepts, turns)
    else:
        finished = bool(points) and pending is None and rules.choose(
            points, _options(concepts, points), history, _guided(hints)) is None
    out["quiz"] = {
        "question": None if pending is None else {
            "turnId": pending[0], "conceptId": pending[1]["concept_id"], "text": pending[1]["question_text"],
            "why": pending[1]["why"] or "", "canSkip": pending[1]["concept_id"] is not None},
        "moveOn": rules.move_on(points, history), "finished": finished}
    return out
