"""CR-004 O5: gli indizi salvati e quanto una risposta era da solo. Senza la 0023 non c'è niente.

Senza dipendenze dal resto della prova: le usano il riscontro, gli esiti conservati e le domande.
"""

from __future__ import annotations

from uuid import UUID

import psycopg

from .domain import oral_ask as rules

COLUMNS = "id, turn_id, concept_id, level, reveals, body, request_id, opened_at, used"
TURNS = ("id, ord, role, state, concept_id, question->>'id' AS question_id, question->>'text' AS question_text, "
         "question->>'why' AS why, question_turn_id, skipped, request_id")


def ready(cur: psycopg.Cursor) -> bool:
    """La 0023 è applicata (e con lei le precedenti)."""
    cur.execute("SELECT to_regclass('app.oral_hint') IS NOT NULL AS ready")
    row = cur.fetchone()
    return row is not None and bool(row["ready"])


def rows(cur: psycopg.Cursor, session_id: UUID) -> list[dict]:
    cur.execute(f"SELECT {COLUMNS} FROM app.oral_hint WHERE session_id = %s "  # noqa: S608
                "ORDER BY requested_at, level", (session_id,))
    return cur.fetchall()


def turns(cur: psycopg.Cursor, session_id: UUID) -> dict[str, dict]:
    """I turni della prova, di tutor e studente, in ordine."""
    cur.execute(f"SELECT {TURNS} FROM app.oral_turn WHERE session_id = %s ORDER BY ord", (session_id,))  # noqa: S608
    return {str(r["id"]): r for r in cur.fetchall()}


def autonomy(hints: list[dict], all_turns: dict[str, dict], concept_id: str, turn_ids: list[str]) -> str:
    """Contano gli indizi di questo punto legati alla risposta (o alla sua domanda). La soluzione vista prima, anche
    in un altro turno, resta vista."""
    linked = {str(t) for t in turn_ids}
    linked |= {str(all_turns[t]["question_turn_id"]) for t in list(linked)
               if t in all_turns and all_turns[t]["question_turn_id"]}
    answered_at = min((all_turns[t]["ord"] for t in map(str, turn_ids) if t in all_turns), default=0)
    mine = []
    for h in hints:
        if h["concept_id"] != concept_id:
            continue
        tid = str(h["turn_id"])
        seen_before = h["level"] >= rules.MAX_LEVEL and tid in all_turns and all_turns[tid]["ord"] < answered_at
        if tid in linked or seen_before:
            mine.append((h["level"], h["used"]))
    return rules.autonomy(mine)


def tools(cur: psycopg.Cursor, session_id: UUID) -> list[str]:
    """CR-004 O7: gli strumenti consentiti usati nella prova. Senza la 0024, nessuno."""
    cur.execute("SELECT to_regclass('app.oral_pref') IS NOT NULL AS ready")
    if not cur.fetchone()["ready"]:
        return []
    cur.execute("SELECT tools FROM app.oral_session WHERE id = %s", (session_id,))
    row = cur.fetchone()
    return list(row["tools"]) if row else []


def by_evidence(cur: psycopg.Cursor, session_id: UUID, evidence: list[dict]) -> dict[UUID, str]:
    """Per ogni prova del confronto, con quali aiuti è arrivata la risposta."""
    hints, all_turns = rows(cur, session_id), turns(cur, session_id)
    # Uno strumento consentito non è un aiuto: senza indizi la risposta resta autonoma, «con lo strumento».
    alone = rules.ALLOWED_TOOLS if tools(cur, session_id) else rules.ALONE
    out = {e["id"]: autonomy(hints, all_turns, e["concept_id"], [t["turnId"] for t in e["turns"]]) for e in evidence}
    return {k: alone if v == rules.ALONE else v for k, v in out.items()}
