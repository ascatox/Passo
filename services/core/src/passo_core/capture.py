"""Acquisizione in linguaggio naturale (CR-001): un messaggio, un riepilogo, una conferma.

Flusso di un messaggio (stesso schema in tre tempi dell'indizio con fonte, B16):
1. In una transazione: il messaggio si salva subito (mai perso, anche con timeout) e si prepara il contesto per
   passo-ai: righe della proposta (p1, p2…) e agenda del profilo come riferimenti opachi (e1, e2…), mai id.
2. Fuori da ogni transazione: passo-ai propone operazioni tipizzate (CREATE, CORRECT, COMPLETE, MOVE).
3. In una nuova transazione: se nel frattempo la proposta è cambiata o è stata chiusa, la risposta si scarta. Altrimenti
   il core risolve le date (fuso Europe/Rome, istante di invio), i riferimenti, i duplicati, le domande, e aggiorna la
   proposta aumentando la revisione. Nessuna scrittura in agenda.

La conferma (`confirm`) applica in una sola transazione le sole righe selezionate, ricontrollando ammissibilità,
appartenenza e versioni; le righe da chiarire diventano bozze in «Da chiarire». Le regole sulle date e sui duplicati
sono qui, deterministiche: il modello non sceglie id, date assolute né autorizzazioni.
"""

from __future__ import annotations

import base64
import logging
import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
import psycopg
from psycopg.types.json import Jsonb
from pydantic import TypeAdapter, ValidationError

from passo_contracts.api import (
    CaptureAnswer,
    CaptureAttachmentIn,
    CaptureConfirm,
    CaptureItem,
    CaptureItemPatch,
    CaptureMessage,
    CaptureOutcome,
    CaptureQuestion,
    CaptureView,
)
from passo_contracts.capture import (
    MAX_ATTACHMENT_BYTES,
    MAX_ATTACHMENT_PAGES,
    MAX_TEXT,
    CaptureAttachment,
    CaptureEnvelope,
    CaptureOp,
    CaptureRequest,
    ContextItem,
    OpKind,
    ProposalRow,
    Selector,
    When,
    WhenType,
    quote_in,
)
from passo_contracts.errors import ErrorCode
from passo_contracts.extraction import Due

from . import agenda, documents, drafts, inspect_file, profiles
from .db import Database, Principal
from .errors import ApiError
from .settings import Settings

log = logging.getLogger("passo.core.capture")

ROME = ZoneInfo("Europe/Rome")
_DUE = TypeAdapter(Due)

WEEKDAYS = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
WD_SHORT = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]
MONTHS = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"]
KIND_WORD = {"EXAM": "Verifica", "HOMEWORK": "Compito", "STUDY": "Studio", "OTHER": "Attività"}

# Motivi che impediscono di salvare una riga come impegno: resta in «Da chiarire» o aspetta una risposta.
BLOCKING = {"DUE_UNKNOWN", "DUE_MISSING", "SUBJECT_MISSING", "TITLE_MISSING", "KIND_MISSING", "PAST_DATE",
            "DATE_MISMATCH", "SIMILAR", "DATE_CONFLICT"}
LATER = "LATER"
# Azioni su impegni già in agenda: mai selezionate per difetto, si scelgono una per una (ACQ07).
EXPLICIT = ("MOVE", "LINK")
MAX_ITEMS = 60

CAPTURE_COLUMNS = ("id, state, revision, reference_at, items, question, notices, outcome, next_item, created_at, "
                   "updated_at, applied_at")


# --- testo e date ---------------------------------------------------------------------------------------------------


def _norm(text: str | None) -> str:
    t = unicodedata.normalize("NFKD", (text or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", t)).strip()


def _same_subject(a: str | None, b: str | None) -> bool:
    return bool(a) and bool(b) and _norm(a) == _norm(b)


def short_date(d: date) -> str:
    return f"{WD_SHORT[d.weekday()]} {d.day} {MONTHS[d.month - 1]}"


def long_date(d: date) -> str:
    return f"{WEEKDAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]}"


def due_label(due: dict | None) -> str:
    if not due:
        return "data da chiarire"
    if due["kind"] == "KNOWN":
        return short_date(date.fromisoformat(due["date"]))
    return "data da comunicare" if due["kind"] == "UNKNOWN" else "senza scadenza"


def label(kind: str | None, subject: str | None, title: str | None, due: dict | None) -> str:
    parts = [subject or "Materia da chiarire", title or KIND_WORD.get(kind or "", "Attività"), due_label(due)]
    return " · ".join(parts)


def local_day(at: datetime) -> date:
    return at.astimezone(ROME).date()


def resolve_when(w: When | None, sent_at: datetime) -> tuple[dict | None, list[str], str | None]:
    """Data dell'operazione rispetto all'istante di invio, nel fuso di Roma. Ritorna (due, motivi, provenienza).
    Con anchor (data scritta nel testo, per esempio di un messaggio inoltrato) «domani» conta da quella data."""
    today = local_day(sent_at)
    start = w.anchor if w is not None and w.anchor is not None else today
    if w is None or w.type is WhenType.MISSING:
        return None, ["DUE_MISSING"], None
    if w.type is WhenType.UNKNOWN:
        return {"kind": "UNKNOWN"}, ["DUE_UNKNOWN"], "INPUT"
    if w.type is WhenType.NONE:
        return {"kind": "NONE"}, [], "INPUT"
    reasons: list[str] = []
    if w.type is WhenType.IN_DAYS:
        d, prov = start + timedelta(days=w.days or 0), "INFERENCE"
    elif w.type is WhenType.WEEKDAY:
        delta = (int(w.weekday or 0) - start.weekday()) % 7 or 7  # il primo giorno così dopo l'invio
        d, prov = start + timedelta(days=delta), "INFERENCE"
    else:
        d, prov = w.date, "INPUT"
        assert d is not None
        if w.weekday is not None and d.weekday() != w.weekday:
            reasons.append("DATE_MISMATCH")
    if d < today:
        reasons.append("PAST_DATE")
    return {"kind": "KNOWN", "date": d.isoformat()}, reasons, prov


# --- righe ------------------------------------------------------------------------------------------------------------


@dataclass
class Draft:
    """Stato in lavorazione di una proposta: righe, domande in coda, avvisi dell'ultimo messaggio."""

    items: list[dict]
    questions: list[dict]
    notices: list[str] = field(default_factory=list)
    next_item: int = 1

    def new_item_id(self) -> str:
        i = f"p{self.next_item}"
        self.next_item += 1
        return i

    def item(self, item_id: str) -> dict | None:
        return next((x for x in self.items if x["id"] == item_id), None)

    def item_for_target(self, target_id: UUID) -> dict | None:
        return next((x for x in self.items if x.get("target") and x["target"]["id"] == str(target_id)
                     and x["state"] != "DUPLICATE"), None)

    def ask(self, q: dict) -> None:
        q["id"] = f"q{uuid4().hex[:10]}"  # mai riusato: una risposta a una domanda vecchia non vale per la nuova
        self.questions.append(q)
        if q.get("itemId") and (it := self.item(q["itemId"])):
            it["state"] = "QUESTION"


def settle(it: dict, questions: list[dict]) -> None:
    """Stato e selezione predefinita di una riga dai suoi motivi. Una riga in attesa di risposta resta QUESTION."""
    if it["state"] == "DUPLICATE":
        it["selected"] = False
        return
    reasons = set(it.get("reasons") or [])
    if it["action"] not in EXPLICIT:
        for name, code in (("subject", "SUBJECT_MISSING"), ("kind", "KIND_MISSING"), ("title", "TITLE_MISSING")):
            if it.get(name):
                reasons.discard(code)
            else:
                reasons.add(code)
    due = it.get("due")
    reasons.discard("DUE_MISSING")
    reasons.discard("DUE_UNKNOWN")
    if due is None:
        reasons.add("DUE_MISSING")
    elif due["kind"] == "UNKNOWN":
        reasons.add("DUE_UNKNOWN")
    it["reasons"] = sorted(reasons)
    waiting = any(q.get("itemId") == it["id"] for q in questions)
    if waiting:
        it["state"] = "QUESTION"
    elif reasons & BLOCKING:
        it["state"] = "NEEDS_CLARIFICATION"
    else:
        it["state"] = "READY"
    it["selected"] = it["state"] == "READY" and it["action"] not in EXPLICIT


def _new_item(dr: Draft, action: str, **fields: Any) -> dict:
    it = {"id": dr.new_item_id(), "action": action, "state": "READY", "kind": None, "oral": None, "subject": None,
          "title": None, "due": None, "pages": None, "exercises": None, "reasons": [], "provenance": {},
          "quote": None, "messageSeq": None, "target": None, "duplicateOf": None, "selected": False}
    it.update(fields)
    return it


def _title_of(op: CaptureOp) -> tuple[str | None, str | None]:
    if op.title:
        return op.title.strip(), "INPUT"
    if op.kind is not None and op.subject:
        word = "Interrogazione" if op.oral else KIND_WORD[op.kind.value]
        return f"{word} di {op.subject.strip().lower()}", "INFERENCE"
    return None, None


# --- contesto: agenda del profilo -----------------------------------------------------------------------------------


@dataclass
class Context:
    commitments: list[dict]
    open_drafts: list[dict]
    refs: dict[str, tuple[str, UUID]]
    items: list[ContextItem]


def load_context(cur: psycopg.Cursor, today: date) -> Context:
    """Impegni attivi e bozze aperte della famiglia (RLS) dal giorno prima in poi: solo quanto serve alla richiesta."""
    cur.execute("SELECT id, kind, subject, title, due_kind, due_date, due_time, exercises, pages_from, pages_to, "
                "version, draft_id "
                "FROM app.commitment WHERE status = 'ACTIVE' AND (due_kind <> 'KNOWN' OR due_date >= %s) "
                "ORDER BY due_date NULLS LAST, created_at LIMIT 40", (today - timedelta(days=1),))
    commitments = cur.fetchall()
    cur.execute("SELECT id, fields, version, deferred_at FROM ingest.draft WHERE status = 'TO_CONFIRM' "
                "ORDER BY created_at LIMIT 20")
    open_drafts = cur.fetchall()
    refs: dict[str, tuple[str, UUID]] = {}
    items: list[ContextItem] = []
    for c in commitments:
        ref = f"e{len(refs) + 1}"
        refs[ref] = ("COMMITMENT", c["id"])
        items.append(ContextItem(ref=ref, status="COMMITMENT", kind=c["kind"], subject=c["subject"], title=c["title"],
                                 due=c["due_date"].isoformat() if c["due_kind"] == "KNOWN" else c["due_kind"],
                                 exercises=list(c["exercises"] or [])))
    for d in open_drafts:
        f = d["fields"] or {}
        due = f.get("due") or {}
        ref = f"e{len(refs) + 1}"
        refs[ref] = ("DRAFT", d["id"])
        items.append(ContextItem(ref=ref, status="DRAFT", kind=f.get("kind"), subject=f.get("subject"),
                                 title=f.get("title"), due=due.get("date") or due.get("kind") or "",
                                 exercises=list(f.get("exercises") or [])))
    return Context(commitments, open_drafts, refs, items)


def _commitment_due(c: dict) -> dict:
    return agenda.due_of(c)


def _commitment_label(c: dict) -> str:
    return label(c["kind"], c["subject"], c["title"], _commitment_due(c))


def _exercises_overlap(a: list[str] | None, b: list[str] | None) -> bool:
    return bool(set(a or []) & set(b or []))


def _same_task(it: dict, kind: str | None, subject: str | None, title: str | None, exercises: list[str] | None) -> bool:
    """Stessa attività: stessa materia e stesso tipo; stesso titolo (o uno contiene l'altro) o stessi esercizi."""
    if it.get("kind") != kind or not _same_subject(it.get("subject"), subject):
        return False
    a, b = _norm(it.get("title")), _norm(title)
    if a and b and (a == b or a in b or b in a):
        return True
    return bool(it.get("exercises")) and set(it.get("exercises") or []) == set(exercises or [])


# --- riconciliazione: duplicati e bozze da completare (ACQ08) -------------------------------------------------------


def reconcile(dr: Draft, ctx: Context, it: dict) -> None:
    """Confronta una riga nuova con le altre righe, con le bozze aperte e con l'agenda. Nessuna fusione silenziosa:
    un duplicato certo esce dal conteggio («Già presenti»), una somiglianza dubbia diventa una domanda."""
    if it["action"] != "CREATE" or it["state"] == "DUPLICATE":
        return
    due = it.get("due")
    # 1 · righe della stessa proposta
    for other in dr.items:
        if other is it or other["action"] != "CREATE" or other["state"] == "DUPLICATE":
            continue
        if other.get("due") == due and _same_task(other, it.get("kind"), it.get("subject"), it.get("title"),
                                                  it.get("exercises")):
            it.update(state="DUPLICATE", duplicateOf=f"Già nella proposta: {label(other['kind'], other['subject'],
                                                                                  other['title'], other['due'])}")
            settle(it, dr.questions)
            return
    # 1b · stessa verifica con due date diverse nella stessa proposta (AT06): si chiede, nessuna data scelta da sola
    if _known(due) and it.get("kind") == "EXAM":
        for other in dr.items:
            if (other is it or other["action"] != "CREATE" or other["state"] == "DUPLICATE"
                    or not _known(other.get("due")) or other["due"] == due):
                continue
            if _same_task(other, it.get("kind"), it.get("subject"), it.get("title"), it.get("exercises")):
                _date_conflict(dr, it, other["due"], {"rowId": other["id"]},
                               label(other["kind"], other["subject"], other["title"], None))
                return
    # 2 · bozze aperte senza data: la nuova riga le completa (AT13) o le ripete
    open_unknown = [d for d in ctx.open_drafts
                    if ((d["fields"] or {}).get("due") or {}).get("kind") in (None, "UNKNOWN")
                    and not dr.item_for_target(d["id"]) and _draft_matches(d, it)]
    if len(open_unknown) == 1:
        d = open_unknown[0]
        if due and due["kind"] in ("KNOWN", "NONE"):
            _to_complete(it, d)
            settle(it, dr.questions)
        else:
            it.update(state="DUPLICATE", duplicateOf=f"Già in Da chiarire: {_draft_label(d)}")
            settle(it, dr.questions)
        return
    # 3 · agenda
    if due is None:
        return
    for c in ctx.commitments:
        if c["kind"] != it.get("kind") or not _same_subject(c["subject"], it.get("subject")):
            continue
        if _commitment_due(c) != due:
            # Stessa verifica già in agenda con un'altra data (AT06): mai uno spostamento automatico.
            if (c["kind"] == "EXAM" and _known(due) and c["due_kind"] == "KNOWN" and not dr.item_for_target(c["id"])
                    and _same_task(it, c["kind"], c["subject"], c["title"], c["exercises"])):
                _date_conflict(dr, it, _commitment_due(c), {"commitmentId": str(c["id"])}, _commitment_label(c))
                return
            continue
        if _same_task(it, c["kind"], c["subject"], c["title"], c["exercises"]):
            it.update(state="DUPLICATE", duplicateOf=f"Già in agenda: {_commitment_label(c)}")
            settle(it, dr.questions)
            return
        if not any(q.get("itemId") == it["id"] for q in dr.questions) and "SIMILAR" not in (it.get("reasons") or []):
            dr.ask({"itemId": it["id"], "kind": "SIMILAR",
                    "text": f"In agenda c'è già «{_commitment_label(c)}». È la stessa attività?",
                    "choices": [{"id": "same", "label": "Sì, è già in agenda"},
                                {"id": "other", "label": "No, è un'altra"}],
                    "payload": {"commitment": _commitment_label(c)}})
            settle(it, dr.questions)
            return


def _known(due: dict | None) -> bool:
    return bool(due) and due.get("kind") == "KNOWN"


def _date_conflict(dr: Draft, it: dict, other_due: dict, payload: dict, other_label: str) -> None:
    """Due fonti, due date per la stessa verifica (AT06). La riga resta da chiarire finché lo studente non sceglie."""
    a = date.fromisoformat(other_due["date"])
    b = date.fromisoformat(it["due"]["date"])
    in_agenda = "commitmentId" in payload
    where = "In agenda" if in_agenda else "Nella proposta"
    it["reasons"] = sorted(set(it.get("reasons") or []) | {"DATE_CONFLICT"})
    dr.ask({"itemId": it["id"], "kind": "DATE_CONFLICT",
            "text": f"{where} «{other_label}» è per {long_date(a)}, qui c'è {long_date(b)}. Qual è la data giusta?",
            "choices": [{"id": "keep", "label": f"{short_date(a)}{' (già in agenda)' if in_agenda else ''}"},
                        {"id": "new", "label": short_date(b),
                         "detail": "propongo lo spostamento" if in_agenda else None},
                        {"id": "both", "label": "Sono due verifiche diverse"}],
            "payload": {**payload, "due": it["due"]}})
    settle(it, dr.questions)


def _draft_matches(d: dict, it: dict) -> bool:
    f = d["fields"] or {}
    if it.get("kind") and f.get("kind") and f.get("kind") != it.get("kind"):
        return False
    if it.get("subject") and f.get("subject") and not _same_subject(f.get("subject"), it.get("subject")):
        return False
    if _exercises_overlap(f.get("exercises"), it.get("exercises")):
        return True
    a, b = _norm(f.get("title")), _norm(it.get("title"))
    return bool(a) and a == b


def _draft_label(d: dict) -> str:
    f = d["fields"] or {}
    return label(f.get("kind"), f.get("subject"), f.get("title"), f.get("due"))


def _to_complete(it: dict, d: dict) -> None:
    f = d["fields"] or {}
    it["action"] = "COMPLETE"
    it["target"] = {"type": "DRAFT", "id": str(d["id"]), "version": d["version"], "kind": f.get("kind"),
                    "subject": f.get("subject"), "title": f.get("title"), "due": f.get("due")}
    for name in ("kind", "subject", "title", "pages", "exercises"):
        if not it.get(name) and f.get(name):
            it[name] = f[name]
            it["provenance"][name] = "INPUT"


# --- applicazione delle operazioni ----------------------------------------------------------------------------------


def _selector_matches_item(sel: Selector | None, it: dict, sent_at: datetime) -> bool:
    if sel is None:
        return False
    if sel.subject and not _same_subject(sel.subject, it.get("subject")):
        return False
    if sel.kind and sel.kind.value != it.get("kind"):
        return False
    if sel.exercises and not _exercises_overlap(sel.exercises, it.get("exercises")):
        return False
    if sel.when is not None:
        due, _, _ = resolve_when(sel.when, sent_at)
        if due != it.get("due"):
            return False
    return bool(sel.subject or sel.kind or sel.exercises or sel.when)


def apply_ops(dr: Draft, ctx: Context, ops: list[CaptureOp], seq: int, sent_at: datetime) -> None:
    for op in ops:
        if op.op is OpKind.CREATE:
            _create(dr, ctx, op, seq, sent_at)
        elif op.op is OpKind.CORRECT:
            _correct(dr, ctx, op, sent_at)
        elif op.op is OpKind.COMPLETE:
            _complete(dr, ctx, op, seq, sent_at)
        elif op.op is OpKind.MOVE:
            _move(dr, ctx, op, seq, sent_at)
        elif op.op is OpKind.LINK:
            _link(dr, ctx, op, seq, sent_at)


def _create(dr: Draft, ctx: Context, op: CaptureOp, seq: int, sent_at: datetime) -> dict | None:
    if len(dr.items) >= MAX_ITEMS:
        dr.notices.append("La proposta è al completo: conferma queste righe e poi continua.")
        return None
    due, reasons, due_prov = resolve_when(op.when, sent_at)
    title, title_prov = _title_of(op)
    prov = {"kind": "INPUT", "subject": "INPUT"} if op.kind else {}
    if title_prov:
        prov["title"] = title_prov
    if due_prov:
        prov["due"] = due_prov
    pages = {"from": op.pages_from, "to": op.pages_to or op.pages_from} if op.pages_from else None
    it = _new_item(dr, "CREATE", kind=op.kind.value if op.kind else None, oral=op.oral,
                   subject=op.subject.strip() if op.subject else None, title=title, due=due, pages=pages,
                   exercises=list(op.exercises) or None, reasons=reasons, provenance=prov, quote=op.quote,
                   messageSeq=seq)
    dr.items.append(it)
    _date_questions(dr, it, op.when, sent_at)
    settle(it, dr.questions)
    reconcile(dr, ctx, it)
    return it


def _date_questions(dr: Draft, it: dict, w: When | None, sent_at: datetime) -> None:
    reasons = it.get("reasons") or []
    if "DATE_MISMATCH" in reasons and w is not None and w.date is not None and w.weekday is not None:
        written = w.date
        by_day, _, _ = resolve_when(When(type=WhenType.WEEKDAY, weekday=w.weekday), sent_at)
        alt = date.fromisoformat(by_day["date"])  # type: ignore[index]
        dr.ask({"itemId": it["id"], "kind": "DATE_MISMATCH",
                "text": f"«{w.quote or 'La data'}»: il {written.day} {MONTHS[written.month - 1]} è "
                        f"{WEEKDAYS[written.weekday()]}, non {WEEKDAYS[w.weekday]}. Quale data vale?",
                "choices": [{"id": "written", "label": long_date(written).capitalize()},
                            {"id": "weekday", "label": long_date(alt).capitalize()}],
                "payload": {"written": written.isoformat(), "weekday": alt.isoformat()}})
    elif "PAST_DATE" in reasons and it.get("due"):
        d = date.fromisoformat(it["due"]["date"])
        dr.ask({"itemId": it["id"], "kind": "PAST_DATE",
                "text": f"{label(it['kind'], it['subject'], it['title'], it['due'])}: {long_date(d)} è già passato. "
                        "La data è giusta?",
                "choices": [{"id": "keep", "label": "Sì, è giusta"}],
                "payload": {}})


def _correct(dr: Draft, ctx: Context, op: CaptureOp, sent_at: datetime) -> None:
    rows = [x for x in dr.items if x["state"] != "DUPLICATE"]
    if op.row:
        found = [x for x in rows if x["id"] == op.row]
    else:
        found = [x for x in rows if _selector_matches_item(op.match, x, sent_at)]
    if len(found) == 1:
        _apply_correction(dr, ctx, found[0], op, sent_at)
    elif len(found) > 1:
        dr.ask({"itemId": None, "kind": "CORRECTION_TARGET", "text": "Quale attività vuoi correggere?",
                "choices": [{"id": x["id"], "label": label(x["kind"], x["subject"], x["title"], x["due"])}
                            for x in found],
                "payload": {"op": op.model_dump(mode="json"), "sentAt": sent_at.isoformat()}})
    else:
        dr.notices.append("Non ho trovato nella proposta la riga da correggere: correggila direttamente nella riga.")


def _apply_correction(dr: Draft, ctx: Context, it: dict, op: CaptureOp, sent_at: datetime) -> None:
    """Rettifica esplicita: vale sulle deduzioni precedenti e cambia solo i valori detti (ACQ06)."""
    changed: list[str] = []
    if op.when is not None:
        due, reasons, _ = resolve_when(op.when, sent_at)
        it["due"] = due
        it["reasons"] = [r for r in it.get("reasons") or [] if r not in ("PAST_DATE", "DATE_MISMATCH")] + reasons
        changed.append("due")
        dr.questions[:] = [q for q in dr.questions if q.get("itemId") != it["id"] or q["kind"] == "SIMILAR"]
        _date_questions(dr, it, op.when, sent_at)
    if it["action"] != "MOVE":
        for name, value in (("kind", op.kind.value if op.kind else None), ("subject", op.subject),
                            ("title", op.title), ("oral", op.oral)):
            if value is not None:
                it[name] = value
                changed.append(name)
        if op.pages_from:
            it["pages"] = {"from": op.pages_from, "to": op.pages_to or op.pages_from}
            changed.append("pages")
        if op.exercises:
            it["exercises"] = list(op.exercises)
            changed.append("exercises")
    for name in changed:
        if name != "oral":
            it["provenance"][name] = "USER"
    if it["state"] == "DUPLICATE":
        return
    settle(it, dr.questions)
    if it["action"] == "CREATE":
        reconcile(dr, ctx, it)
    if changed:
        dr.notices.append(f"Ho corretto: {label(it['kind'], it['subject'], it['title'], it['due'])}.")


def _complete(dr: Draft, ctx: Context, op: CaptureOp, seq: int, sent_at: datetime) -> None:
    candidates = [d for d in ctx.open_drafts if not dr.item_for_target(d["id"])]
    if op.target and ctx.refs.get(op.target, ("", None))[0] == "DRAFT":
        chosen = [d for d in candidates if d["id"] == ctx.refs[op.target][1]]
    else:
        sel = op.match or Selector()
        chosen = [d for d in candidates if _draft_selector(sel, d)]
    if len(chosen) == 1:
        _complete_item(dr, ctx, chosen[0], op, seq, sent_at)
    elif len(chosen) > 1:
        dr.ask({"itemId": None, "kind": "COMPLETE_TARGET", "text": "Quale attività in «Da chiarire» completi?",
                "choices": [{"id": str(d["id"]), "label": _draft_label(d)} for d in chosen]
                + [{"id": "new", "label": "È un'attività nuova"}],
                "payload": {"op": op.model_dump(mode="json"), "seq": seq, "sentAt": sent_at.isoformat()}})
    else:
        _create(dr, ctx, _as_create(op), seq, sent_at)


def _draft_selector(sel: Selector, d: dict) -> bool:
    f = d["fields"] or {}
    if sel.subject and not _same_subject(sel.subject, f.get("subject")):
        return False
    if sel.kind and f.get("kind") and sel.kind.value != f.get("kind"):
        return False
    if sel.exercises and not _exercises_overlap(sel.exercises, f.get("exercises")):
        return False
    return bool(sel.subject or sel.kind or sel.exercises)


def _as_create(op: CaptureOp) -> CaptureOp:
    sel = op.match or Selector()
    return op.model_copy(update={"op": OpKind.CREATE, "kind": op.kind or sel.kind, "subject": op.subject or sel.subject,
                                 "exercises": op.exercises or sel.exercises, "target": None, "match": None})


def _complete_item(dr: Draft, ctx: Context, d: dict, op: CaptureOp, seq: int, sent_at: datetime) -> None:
    due, reasons, _ = resolve_when(op.when, sent_at)
    it = _new_item(dr, "COMPLETE", due=due, reasons=reasons, quote=op.quote, messageSeq=seq,
                   provenance={"due": "USER"} if due else {})
    _to_complete(it, d)
    if op.title:
        it["title"] = op.title
    dr.items.append(it)
    _date_questions(dr, it, op.when, sent_at)
    settle(it, dr.questions)


def _move(dr: Draft, ctx: Context, op: CaptureOp, seq: int, sent_at: datetime) -> None:
    due, reasons, _ = resolve_when(op.when, sent_at)
    sel = op.match or Selector()
    today = local_day(sent_at)
    candidates = [c for c in ctx.commitments if c["due_kind"] != "KNOWN" or c["due_date"] >= today]
    if op.target and ctx.refs.get(op.target, ("", None))[0] == "COMMITMENT":
        found = [c for c in candidates if c["id"] == ctx.refs[op.target][1]]
    else:
        found = [c for c in candidates
                 if (not sel.subject or _same_subject(sel.subject, c["subject"]))
                 and (not sel.kind or sel.kind.value == c["kind"])
                 and (not sel.exercises or _exercises_overlap(sel.exercises, c["exercises"]))
                 and (sel.subject or sel.kind or sel.exercises)]
    found = [c for c in found if not dr.item_for_target(c["id"])]
    what = label(sel.kind.value if sel.kind else None, sel.subject, None, None).rsplit(" · ", 1)[0]
    if due is None or due["kind"] != "KNOWN":
        dr.notices.append(f"Non ho capito la nuova data per «{what}»: scrivila con il giorno.")
        return
    if len(found) == 1:
        _move_item(dr, found[0], due, reasons, op, seq)
    elif len(found) > 1:
        dr.ask({"itemId": None, "kind": "MOVE_TARGET",
                "text": f"Quale {(KIND_WORD.get(sel.kind.value) if sel.kind else 'attività').lower()}"
                        f"{' di ' + sel.subject.lower() if sel.subject else ''}?",
                "choices": [{"id": str(c["id"]), "label": c["title"],
                             "detail": due_label(_commitment_due(c))} for c in found],
                "payload": {"due": due, "reasons": reasons, "op": op.model_dump(mode="json"), "seq": seq}})
    else:
        when = long_date(date.fromisoformat(due["date"]))
        dr.ask({"itemId": None, "kind": "MOVE_CREATE",
                "text": f"Non trovo «{what}» in agenda. La aggiungo come nuova per {when}?",
                "choices": [{"id": "create", "label": "Sì, aggiungila"}],
                "payload": {"op": op.model_dump(mode="json"), "seq": seq, "sentAt": sent_at.isoformat()}})


def _move_item(dr: Draft, c: dict, due: dict, reasons: list[str], op: CaptureOp, seq: int) -> None:
    before = _commitment_due(c)
    if before == due:
        dr.notices.append(f"«{_commitment_label(c)}» è già in agenda per quel giorno.")
        return
    it = _new_item(dr, "MOVE", kind=c["kind"], subject=c["subject"], title=c["title"], due=due,
                   reasons=[r for r in reasons if r == "PAST_DATE"], quote=op.quote, messageSeq=seq,
                   provenance={"due": "USER"},
                   target={"type": "COMMITMENT", "id": str(c["id"]), "version": c["version"], "kind": c["kind"],
                           "subject": c["subject"], "title": c["title"], "due": before})
    dr.items.append(it)
    settle(it, dr.questions)


def _link(dr: Draft, ctx: Context, op: CaptureOp, seq: int, sent_at: datetime) -> None:
    """Caso D (CR-001, AT07): pagine di studio in un allegato. Nessuna attività nuova: si propone di collegare le pagine
    a una verifica già in agenda (prima/dopo, non selezionata). Il file non si conserva: si salvano solo i numeri."""
    if op.pages_from is None:
        dr.notices.append("Sembrano materiali di studio, non compiti: non creo attività.")
        return
    sel = op.match or Selector()
    today = local_day(sent_at)
    exams = [c for c in ctx.commitments if c["kind"] == "EXAM" and c["due_kind"] == "KNOWN" and c["due_date"] >= today]
    if op.target and ctx.refs.get(op.target, ("", None))[0] == "COMMITMENT":
        found = [c for c in exams if c["id"] == ctx.refs[op.target][1]]
    else:
        subject = sel.subject or op.subject
        found = [c for c in exams if subject and _same_subject(subject, c["subject"])]
    found = [c for c in found if not dr.item_for_target(c["id"])]
    pages = {"from": op.pages_from, "to": op.pages_to or op.pages_from}
    if len(found) == 1:
        _link_item(dr, found[0], pages, op, seq)
    elif len(found) > 1:
        dr.ask({"itemId": None, "kind": "LINK_TARGET",
                "text": f"A quale verifica collego le pagine {_pages_text(pages)}?",
                "choices": [{"id": str(c["id"]), "label": c["title"], "detail": due_label(_commitment_due(c))}
                            for c in found],
                "payload": {"pages": pages, "op": op.model_dump(mode="json"), "seq": seq}})
    else:
        dr.notices.append(f"Sembrano pagine di studio ({_pages_text(pages)}), non compiti: non creo attività. "
                          "Non trovo una verifica a cui collegarle.")


def _pages_text(p: dict) -> str:
    return f"{p['from']}" if p["from"] == p["to"] else f"{p['from']}–{p['to']}"


def _link_item(dr: Draft, c: dict, pages: dict, op: CaptureOp, seq: int) -> None:
    before = {"from": c["pages_from"], "to": c["pages_to"] or c["pages_from"]} if c.get("pages_from") else None
    if before == pages:
        dr.notices.append(f"Le pagine {_pages_text(pages)} sono già sulla «{_commitment_label(c)}».")
        return
    it = _new_item(dr, "LINK", kind=c["kind"], subject=c["subject"], title=c["title"], due=_commitment_due(c),
                   pages=pages, quote=op.quote, messageSeq=seq, provenance={"pages": "INPUT"},
                   target={"type": "COMMITMENT", "id": str(c["id"]), "version": c["version"], "kind": c["kind"],
                           "subject": c["subject"], "title": c["title"], "due": _commitment_due(c), "pages": before})
    dr.items.append(it)
    settle(it, dr.questions)


# --- domande (ACQ05) --------------------------------------------------------------------------------------------------


def answer_question(dr: Draft, ctx: Context, q: dict, choice: str) -> None:
    dr.questions.remove(q)
    kind, payload = q["kind"], q.get("payload") or {}
    it = dr.item(q["itemId"]) if q.get("itemId") else None
    valid = {c["id"] for c in q["choices"]} | {LATER}
    if choice not in valid:
        dr.questions.insert(0, q)
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Scelta non prevista", fields=["choice"])
    if kind in ("PAST_DATE", "DATE_MISMATCH") and it is not None:
        if choice != LATER:
            if kind == "DATE_MISMATCH":
                d = date.fromisoformat(payload[choice])
                it["due"] = {"kind": "KNOWN", "date": d.isoformat()}
                it["reasons"] = [r for r in it["reasons"] if r != "DATE_MISMATCH"]
                if d < local_day(datetime.now(ROME)) and "PAST_DATE" not in it["reasons"]:
                    it["reasons"].append("PAST_DATE")
                it["reasons"] = [r for r in it["reasons"] if r != "PAST_DATE"]
            else:
                it["reasons"] = [r for r in it["reasons"] if r != "PAST_DATE"]
            it["provenance"]["due"] = "USER"
        settle(it, dr.questions)
        if choice != LATER:
            reconcile(dr, ctx, it)
    elif kind == "DATE_CONFLICT" and it is not None:
        if choice == "both":
            it["reasons"] = [r for r in it["reasons"] if r != "DATE_CONFLICT"]
        elif choice == "keep":
            other = payload.get("commitmentId") and next(
                (c for c in ctx.commitments if str(c["id"]) == payload["commitmentId"]), None)
            where = f"Già in agenda: {_commitment_label(other)}" if other else "Già nella proposta"
            it.update(state="DUPLICATE", duplicateOf=where)
        elif choice == "new":
            if payload.get("commitmentId"):
                c = next((x for x in ctx.commitments if str(x["id"]) == payload["commitmentId"]), None)
                dr.items.remove(it)
                dr.questions[:] = [x for x in dr.questions if x.get("itemId") != it["id"]]
                if c is None:
                    dr.notices.append("Quella verifica non è più in agenda.")
                else:  # diventa uno spostamento esplicito, con prima/dopo, non selezionato
                    _move_item(dr, c, payload["due"], [], CaptureOp(op=OpKind.MOVE, quote=it.get("quote") or "-"),
                               it.get("messageSeq") or 1)
                return
            row = dr.item(payload.get("rowId", ""))
            if row is not None:  # vale la nuova data: la riga precedente la prende, questa esce
                row["due"] = payload["due"]
                settle(row, dr.questions)
            it.update(state="DUPLICATE", duplicateOf="Già nella proposta, con la data scelta")
        if it in dr.items:
            settle(it, dr.questions)
    elif kind == "SIMILAR" and it is not None:
        if choice == "same":
            it.update(state="DUPLICATE", duplicateOf=f"Già in agenda: {payload.get('commitment', '')}")
        elif choice == "other":
            it["reasons"] = [r for r in it["reasons"] if r != "SIMILAR"]
        else:
            it["reasons"] = sorted(set(it["reasons"]) | {"SIMILAR"})
        settle(it, dr.questions)
    elif kind == "CORRECTION_TARGET":
        if choice != LATER and (row := dr.item(choice)):
            op = CaptureOp.model_validate(payload["op"])
            _apply_correction(dr, ctx, row, op, datetime.fromisoformat(payload["sentAt"]))
    elif kind == "MOVE_TARGET":
        if choice != LATER:
            c = next((x for x in ctx.commitments if str(x["id"]) == choice), None)
            if c is None:
                dr.notices.append("Quell'impegno non è più in agenda.")
            else:
                _move_item(dr, c, payload["due"], payload["reasons"], CaptureOp.model_validate(payload["op"]),
                           payload["seq"])
    elif kind == "LINK_TARGET":
        if choice != LATER:
            c = next((x for x in ctx.commitments if str(x["id"]) == choice), None)
            if c is None:
                dr.notices.append("Quella verifica non è più in agenda.")
            else:
                _link_item(dr, c, payload["pages"], CaptureOp.model_validate(payload["op"]), payload["seq"])
    elif kind == "MOVE_CREATE":
        if choice == "create":
            op = CaptureOp.model_validate(payload["op"])
            _create(dr, ctx, _as_create(op), payload["seq"], datetime.fromisoformat(payload["sentAt"]))
    elif kind == "COMPLETE_TARGET":
        op = CaptureOp.model_validate(payload["op"])
        sent_at = datetime.fromisoformat(payload["sentAt"])
        if choice == "new":
            _create(dr, ctx, _as_create(op), payload["seq"], sent_at)
        elif choice != LATER:
            d = next((x for x in ctx.open_drafts if str(x["id"]) == choice), None)
            if d is not None:
                _complete_item(dr, ctx, d, op, payload["seq"], sent_at)


# --- modalità (CR-002) -----------------------------------------------------------------------------------------------

_MODE_CACHE: dict[str, tuple[float, str]] = {}
MODE_TTL_S = 30


def capture_mode(settings: Settings, ai: httpx.Client) -> str:
    """LIVE: testo interpretato dal fornitore reale autorizzato. REPLAY: frasi sintetiche, solo nella demo. OFF:
    nessuna interpretazione (fornitore non configurato o non raggiungibile): resta l'inserimento manuale."""
    now = time.monotonic()
    hit = _MODE_CACHE.get("mode")
    if hit and now - hit[0] < MODE_TTL_S:
        mode = hit[1]
    else:
        try:
            r = ai.get("/healthz", timeout=2)
            mode = (r.json() or {}).get("capture", "OFF") if r.status_code == 200 else "OFF"
        except (httpx.HTTPError, ValueError):
            mode = "OFF"
        _MODE_CACHE["mode"] = (now, mode)
    if mode == "REPLAY" and not settings.demo:
        return "OFF"  # il replay non è un'interpretazione: fuori dalla demo non si offre
    return mode if mode in ("LIVE", "REPLAY") else "OFF"


# --- persistenza e vista ----------------------------------------------------------------------------------------------


def _row(cur: psycopg.Cursor, capture_id: UUID, *, lock: bool = False) -> dict:
    cur.execute(f"SELECT {CAPTURE_COLUMNS} FROM ingest.capture WHERE id = %s"  # noqa: S608
                + (" FOR UPDATE" if lock else ""), (capture_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)  # anche per acquisizioni di un'altra famiglia (RLS)
    return row


def _draft_of(row: dict) -> Draft:
    return Draft(items=list(row["items"] or []), questions=list(row["question"] or []), notices=[],
                 next_item=row["next_item"])


def _save(cur: psycopg.Cursor, capture_id: UUID, dr: Draft, *, bump: bool = True) -> None:
    cur.execute("UPDATE ingest.capture SET items = %s, question = %s, notices = %s, next_item = %s, "
                "revision = revision + %s, updated_at = now() WHERE id = %s",
                (Jsonb(dr.items), Jsonb(dr.questions), Jsonb(dr.notices), dr.next_item, 1 if bump else 0,
                 capture_id))


def view(cur: psycopg.Cursor, capture_id: UUID) -> CaptureView:
    row = _row(cur, capture_id)
    cur.execute("SELECT seq, text, sent_at, status, error_code, attachments FROM ingest.capture_message "
                "WHERE capture_id = %s ORDER BY seq", (capture_id,))
    messages = [CaptureMessage(seq=m["seq"], text=m["text"], sent_at=m["sent_at"], status=m["status"],
                               error_code=m["error_code"], attachments=m["attachments"] or [])
                for m in cur.fetchall()]
    items = [CaptureItem.model_validate(x) for x in sorted(row["items"] or [], key=_order)]
    questions = list(row["question"] or [])
    q = questions[0] if questions else None
    question = CaptureQuestion.model_validate({k: v for k, v in q.items() if k != "payload"}) if q else None
    return CaptureView(id=row["id"], state=row["state"], revision=row["revision"], reference_at=row["reference_at"],
                       items=items, question=question, questions_left=max(0, len(questions) - 1),
                       notices=list(row["notices"] or []), messages=messages,
                       selected_ids=[x.id for x in items if x.selected],
                       outcome=CaptureOutcome.model_validate(row["outcome"]) if row["outcome"] else None,
                       applied_at=row["applied_at"], updated_at=row["updated_at"])


def _order(it: dict) -> tuple:
    due = it.get("due") or {}
    known = due.get("date")
    return (0 if known else 1, known or "9999", int(it["id"][1:]))


def list_captures(cur: psycopg.Cursor, state: str, limit: int) -> list[CaptureView]:
    if state == "APPLIED":
        cur.execute("SELECT id FROM ingest.capture WHERE state = 'APPLIED' AND applied_at > now() - interval '1 day' "
                    "ORDER BY applied_at DESC LIMIT %s", (limit,))
    else:
        cur.execute("SELECT id FROM ingest.capture WHERE state = %s ORDER BY updated_at DESC LIMIT %s", (state, limit))
    return [view(cur, r["id"]) for r in cur.fetchall()]


def _check_open(row: dict, revision: int | None) -> None:
    if row["state"] != "REVIEW":
        raise ApiError(409, ErrorCode.CAPTURE_CLOSED, "La proposta è già chiusa")
    if revision is not None and revision != row["revision"]:
        raise ApiError(409, ErrorCode.CAPTURE_STALE, "La proposta è cambiata: rivedila prima di continuare",
                       current_revision=row["revision"])


# --- messaggi ---------------------------------------------------------------------------------------------------------


@dataclass
class _Pending:
    household_id: UUID
    capture_id: UUID
    seq: int
    text: str
    sent_at: datetime
    base_revision: int
    ctx: Context
    rows: list[ProposalRow]
    attachments: list[CaptureAttachment] = field(default_factory=list)  # solo in memoria, mai nel database
    infos: list[dict] = field(default_factory=list)


# --- allegati (CR-002 I3.4) -------------------------------------------------------------------------------------------


def check_attachments(items: list[CaptureAttachmentIn]) -> tuple[list[CaptureAttachment], list[dict]]:
    """Controlla ogni allegato per conto suo: uno illeggibile non fa perdere gli altri. Il tipo si ricava dal
    contenuto; un PDF con testo passa al fornitore come testo, una scansione come documento. Restituisce gli
    allegati da inviare e, per tutti, i soli metadati da conservare (tipo, pagine, esito). Mai il contenuto."""
    out: list[CaptureAttachment] = []
    infos: list[dict] = []
    for n, a in enumerate(items, start=1):
        kind = "PDF" if a.mime == "application/pdf" else "IMAGE"
        try:
            data = base64.b64decode(a.data_b64, validate=True)
        except ValueError:
            infos.append({"kind": kind, "status": "REJECTED", "errorCode": ErrorCode.UNREADABLE.value})
            continue
        if len(data) > MAX_ATTACHMENT_BYTES:
            infos.append({"kind": kind, "status": "REJECTED", "errorCode": ErrorCode.TOO_LARGE.value})
            continue
        try:
            ins = inspect_file.inspect(data, a.mime, max_pages=MAX_ATTACHMENT_PAGES)
        except inspect_file.InspectError as exc:
            infos.append({"kind": kind, "status": "REJECTED", "errorCode": exc.code.value})
            continue
        aid = f"a{n}"
        data = inspect_file.strip_metadata(data, ins.mime)  # Fase 7b: niente EXIF o posizione verso il modello
        if ins.mime == "application/pdf" and all(ins.pages):
            text = "\n\n".join(f"[pagina {i}]\n{t}" for i, t in enumerate(ins.pages, start=1))[: MAX_TEXT * 5]
            out.append(CaptureAttachment(id=aid, mime=ins.mime, pages=ins.page_count, text=text))
        else:
            out.append(CaptureAttachment(id=aid, mime=ins.mime, pages=ins.page_count,
                                         content_b64=base64.b64encode(data).decode()))
        infos.append({"kind": kind, "pages": ins.page_count if kind == "PDF" else None, "status": "SENT",
                      "id": aid})
    return out, infos


def _public_infos(infos: list[dict]) -> list[dict]:
    return [{k: v for k, v in i.items() if k != "id"} for i in infos]


def _rows_for_ai(items: list[dict]) -> list[ProposalRow]:
    out = []
    for it in items:
        if it["state"] == "DUPLICATE":
            continue
        due = it.get("due") or {}
        out.append(ProposalRow(id=it["id"], kind=it.get("kind"), subject=it.get("subject"), title=it.get("title"),
                               due=due.get("date") or due.get("kind") or ""))
    return out


def _prepare(cur: psycopg.Cursor, household_id: UUID, capture_id: UUID, text: str | None,
             attachments: list[CaptureAttachmentIn] | None = None, *, retry: bool = False) -> _Pending:
    """Nuovo messaggio (testo e allegati) o ripetizione dell'ultimo non riuscito (retry)."""
    row = _row(cur, capture_id)
    sent, infos = check_attachments(attachments or [])
    if retry:
        cur.execute("SELECT seq, text, attachments FROM ingest.capture_message WHERE capture_id = %s "
                    "ORDER BY seq DESC LIMIT 1 FOR UPDATE", (capture_id,))
        last = cur.fetchone()
        if last is None:
            raise ApiError(404, ErrorCode.NOT_FOUND)
        if any(i.get("status") == "SENT" for i in last["attachments"] or []):
            # I file non si conservano: per riprovare vanno allegati di nuovo (il client li tiene finché serve).
            raise ApiError(409, ErrorCode.CAPTURE_STALE, "Allega di nuovo i file per riprovare",
                           current_revision=row["revision"])
        cur.execute("UPDATE ingest.capture_message SET status = 'PENDING', error_code = NULL, base_revision = %s "
                    "WHERE capture_id = %s AND seq = %s AND status IN ('FAILED', 'UNHANDLED') "
                    "RETURNING seq, text, sent_at", (row["revision"], capture_id, last["seq"]))
        m = cur.fetchone()
        if m is None:
            raise ApiError(409, ErrorCode.CAPTURE_STALE, "Nessun messaggio da riprovare",
                           current_revision=row["revision"])
    else:
        cur.execute("INSERT INTO ingest.capture_message "
                    "(household_id, capture_id, seq, text, sent_at, base_revision, attachments) "
                    "SELECT %s, %s, coalesce(max(seq), 0) + 1, %s, now() + (c.reference_at - c.created_at), %s, %s "
                    "FROM ingest.capture c LEFT JOIN ingest.capture_message m ON m.capture_id = c.id "
                    "WHERE c.id = %s GROUP BY c.id RETURNING seq, text, sent_at",
                    (household_id, capture_id, text or "", row["revision"], Jsonb(infos), capture_id))
        m = cur.fetchone()
    ctx = load_context(cur, local_day(m["sent_at"]))
    return _Pending(household_id, capture_id, m["seq"], m["text"], m["sent_at"], row["revision"], ctx,
                    _rows_for_ai(row["items"] or []), sent, infos)


def _call_ai(settings: Settings, ai: httpx.Client, p: _Pending) -> tuple[CaptureEnvelope | None, str, int]:
    if not p.text.strip() and not p.attachments:
        # Solo allegati, tutti scartati dal core: nessuna chiamata. Il codice del primo scarto spiega perché.
        code = next((i.get("errorCode") for i in p.infos if i.get("errorCode")), ErrorCode.UNREADABLE.value)
        return None, code, 0
    req = CaptureRequest(request_id=uuid4(), text=p.text, sent_at=p.sent_at, context=p.ctx.items, rows=p.rows,
                         attachments=p.attachments, origin="PHOTO" if p.attachments else "MESSAGE")
    timeout = settings.capture_timeout_s * (2 if p.attachments else 1)  # immagini e PDF richiedono più tempo
    t0 = time.monotonic()
    envelope, outcome = None, "TIMEOUT"
    try:
        r = ai.post("/internal/v1/capture", json=req.model_dump(mode="json"), timeout=timeout,
                    headers={"X-Passo-Service-Token": settings.service_token})
        if r.status_code == 200:
            envelope = CaptureEnvelope.model_validate(r.json())
            outcome = "OK"
        elif r.status_code == 422 and (r.json() or {}).get("code") == ErrorCode.CAPTURE_UNHANDLED.value:
            outcome = "CAPTURE_UNHANDLED"
        elif r.status_code == 429:
            outcome = "BUDGET_EXCEEDED"
        elif r.status_code == 502:
            outcome = "INVALID_RESPONSE"
    except (httpx.TimeoutException, httpx.TransportError):
        outcome = "TIMEOUT"
    except (ValueError, ValidationError):
        outcome = "INVALID_RESPONSE"
    return envelope, outcome, int((time.monotonic() - t0) * 1000)


def _finish(cur: psycopg.Cursor, p: _Pending, envelope: CaptureEnvelope | None, outcome: str, latency: int) -> None:
    row = _row(cur, p.capture_id, lock=True)
    cur.execute("SELECT status FROM ingest.capture_message WHERE capture_id = %s AND seq = %s FOR UPDATE",
                (p.capture_id, p.seq))
    msg = cur.fetchone()
    meta = envelope.meta.model_dump(mode="json") if envelope else {}
    usage = meta.get("usage") or {}
    cur.execute("INSERT INTO lab.ai_usage (household_id, operation, mode, outcome, cost_known, cost_eur, latency_ms) "
                "VALUES (%s, 'CAPTURE', %s, %s, %s, %s, %s)",
                (p.household_id, meta.get("mode", "REPLAY"), outcome, bool(usage.get("cost_known")),
                 usage.get("cost_eur"), latency))
    if msg is None or msg["status"] != "PENDING":
        return
    if row["state"] != "REVIEW" or row["revision"] != p.base_revision:
        # Risposta tardiva: non sovrascrive una rettifica né riapre una proposta chiusa.
        cur.execute("UPDATE ingest.capture_message SET status = 'SUPERSEDED' WHERE capture_id = %s AND seq = %s",
                    (p.capture_id, p.seq))
        if row["state"] == "REVIEW":
            cur.execute("UPDATE ingest.capture SET notices = %s, updated_at = now() WHERE id = %s",
                        (Jsonb(["Il messaggio è arrivato dopo una modifica alla proposta: rimandalo se serve."]),
                         p.capture_id))
        return
    if outcome != "OK" or envelope is None:
        status = "UNHANDLED" if outcome == "CAPTURE_UNHANDLED" else "FAILED"
        code = ErrorCode.CAPTURE_UNHANDLED.value if status == "UNHANDLED" else (
            outcome if outcome in ErrorCode.__members__ else ErrorCode.AI_UNAVAILABLE.value)
        cur.execute("UPDATE ingest.capture_message SET status = %s, error_code = %s, attachments = %s "
                    "WHERE capture_id = %s AND seq = %s",
                    (status, code, Jsonb(_public_infos(p.infos)), p.capture_id, p.seq))
        log.info("acquisizione non interpretata: %s", code)
        return
    sent_ids = {a.id for a in p.attachments}
    readings = {r.attachment: r for r in envelope.output.readings if r.attachment in sent_ids}
    sources = [p.text] + [r.text for r in readings.values() if r.readable]
    ops = [op for op in envelope.output.ops if any(quote_in(op.quote, t) for t in sources)]
    dropped = len(envelope.output.ops) - len(ops)
    if dropped:
        log.info("acquisizione: %d operazioni scartate (citazione assente dal messaggio)", dropped)
    dr = _draft_of(row)
    apply_ops(dr, p.ctx, ops, p.seq, p.sent_at)
    infos, unreadable = [], []
    for n, i in enumerate(p.infos, start=1):
        i = dict(i)
        if i.get("status") == "SENT":
            r = readings.get(i["id"])
            i["status"] = "READ" if r is not None and r.readable else "UNREADABLE"
        if i["status"] in ("UNREADABLE", "REJECTED"):
            unreadable.append(n)
        infos.append(i)
    if unreadable:
        which = ", ".join(str(n) for n in unreadable)
        dr.notices.append(f"Non riesco a leggere l'allegato {which}: rifai la foto con più luce o scrivi i compiti."
                          if len(unreadable) == 1 else
                          f"Non riesco a leggere gli allegati {which}: rifai le foto con più luce o scrivi i compiti.")
    if dropped:
        dr.notices.append("Una parte del messaggio non è stata usata: controlla che non manchi nulla.")
    if not ops:
        dr.notices.append("Non ho trovato attività scolastiche in questo messaggio.")
    _save(cur, p.capture_id, dr)
    cur.execute("UPDATE ingest.capture_message SET status = 'DONE', attachments = %s "
                "WHERE capture_id = %s AND seq = %s",
                (Jsonb(_public_infos(infos)), p.capture_id, p.seq))
    log.info("acquisizione: %d operazioni, %d righe, %d domande", len(ops), len(dr.items), len(dr.questions))


def _process(db: Database, settings: Settings, ai: httpx.Client, principal: Principal, p: _Pending) -> CaptureView:
    envelope, outcome, latency = _call_ai(settings, ai, p)
    with db.household_tx(principal) as (cur, ctx):
        if ctx.household_id != p.household_id:  # famiglia cambiata o revocata durante la richiesta
            raise ApiError(404, ErrorCode.NOT_FOUND)
        _finish(cur, p, envelope, outcome, latency)
        return view(cur, p.capture_id)


def _require_consent(cur: psycopg.Cursor, settings: Settings, ai: httpx.Client,
                     attachments: list[CaptureAttachmentIn] | None) -> None:
    """Fase 7b (D6): foto e PDF veri partono verso il fornitore reale solo con il consenso dell'adulto. Il replay
    della demo non manda nulla fuori."""
    if attachments and capture_mode(settings, ai) == "LIVE" and not documents.active(cur):
        raise ApiError(403, ErrorCode.CONSENT_REQUIRED,
                       "Per leggere foto e PDF serve il consenso di un adulto: Profilo, «Documenti veri»")


def create(db: Database, settings: Settings, ai: httpx.Client, principal: Principal, text: str | None,
           reference_at: datetime | None, attachments: list[CaptureAttachmentIn] | None = None) -> CaptureView:
    if reference_at is not None and not settings.is_local:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "referenceAt solo nell'ambiente di prova",
                       fields=["referenceAt"])
    if reference_at is not None and reference_at.tzinfo is None:
        reference_at = reference_at.replace(tzinfo=ROME)
    with db.household_tx(principal) as (cur, ctx):
        _require_consent(cur, settings, ai, attachments)
        cur.execute("INSERT INTO ingest.capture (household_id, profile_id, reference_at) "
                    "VALUES (%s, %s, coalesce(%s, now())) RETURNING id",
                    (ctx.household_id, profiles.default_profile_id(cur), reference_at))
        capture_id = cur.fetchone()["id"]
        p = _prepare(cur, ctx.household_id, capture_id, text, attachments)
    return _process(db, settings, ai, principal, p)


def add_message(db: Database, settings: Settings, ai: httpx.Client, principal: Principal, capture_id: UUID,
                revision: int, text: str | None, attachments: list[CaptureAttachmentIn] | None = None) -> CaptureView:
    with db.household_tx(principal) as (cur, ctx):
        _check_open(_row(cur, capture_id, lock=True), revision)
        _require_consent(cur, settings, ai, attachments)
        p = _prepare(cur, ctx.household_id, capture_id, text, attachments)
    return _process(db, settings, ai, principal, p)


def retry(db: Database, settings: Settings, ai: httpx.Client, principal: Principal, capture_id: UUID,
          revision: int) -> CaptureView:
    with db.household_tx(principal) as (cur, ctx):
        _check_open(_row(cur, capture_id, lock=True), revision)
        p = _prepare(cur, ctx.household_id, capture_id, None, retry=True)
    return _process(db, settings, ai, principal, p)


# --- modifiche sulla proposta -----------------------------------------------------------------------------------------


def patch_item(cur: psycopg.Cursor, capture_id: UUID, item_id: str, body: CaptureItemPatch) -> CaptureView:
    """Correzione sul singolo valore (ACQ06): le altre righe e le correzioni precedenti restano."""
    row = _row(cur, capture_id, lock=True)
    _check_open(row, body.revision)
    dr = _draft_of(row)
    it = dr.item(item_id)
    if it is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if it["state"] == "DUPLICATE":
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Riga già presente in agenda", fields=["state"])
    sent = body.model_fields_set - {"revision"}
    if it["action"] == "LINK" and sent:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Un collegamento si sceglie o si toglie", fields=sorted(sent))
    if it["action"] == "MOVE" and sent - {"due"}:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Di uno spostamento si cambia solo la data",
                       fields=sorted(sent - {"due"}))
    for name in sorted(sent):
        value = getattr(body, name)
        if name == "due":
            value = value.model_dump(mode="json") if value is not None else None
            dr.questions[:] = [q for q in dr.questions if not (q.get("itemId") == item_id
                                                                and q["kind"] in ("PAST_DATE", "DATE_MISMATCH"))]
            it["reasons"] = [r for r in it.get("reasons") or [] if r not in ("PAST_DATE", "DATE_MISMATCH")]
        elif hasattr(value, "value"):
            value = value.value
        it[name] = value.strip() if isinstance(value, str) else value
        it["provenance"][name] = "USER"
    settle(it, dr.questions)
    if it["action"] == "CREATE":
        ctx = load_context(cur, local_day(datetime.now(ROME)))
        reconcile(dr, ctx, it)
    _save(cur, capture_id, dr)
    return view(cur, capture_id)


def remove_item(cur: psycopg.Cursor, capture_id: UUID, item_id: str, revision: int) -> CaptureView:
    """«Togli» (CR-002): la riga esce dalla proposta, con le sue domande. Non tocca nulla in agenda: una modifica a
    un impegno esistente semplicemente non si fa."""
    row = _row(cur, capture_id, lock=True)
    _check_open(row, revision)
    dr = _draft_of(row)
    it = dr.item(item_id)
    if it is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    dr.items.remove(it)
    dr.questions[:] = [q for q in dr.questions if q.get("itemId") != item_id]
    dr.notices.append(f"Tolta dalla proposta: {label(it['kind'], it['subject'], it['title'], it['due'])}.")
    _save(cur, capture_id, dr)
    return view(cur, capture_id)


def answer(cur: psycopg.Cursor, capture_id: UUID, body: CaptureAnswer) -> CaptureView:
    row = _row(cur, capture_id, lock=True)
    _check_open(row, body.revision)
    dr = _draft_of(row)
    q = dr.questions[0] if dr.questions else None
    if q is None or q["id"] != body.question_id:
        raise ApiError(409, ErrorCode.CAPTURE_STALE, "Domanda non più attuale", current_revision=row["revision"])
    ctx = load_context(cur, local_day(row["reference_at"]))
    answer_question(dr, ctx, q, body.choice)
    _save(cur, capture_id, dr)
    return view(cur, capture_id)


def cancel(cur: psycopg.Cursor, capture_id: UUID) -> CaptureView:
    """Annullare lascia l'agenda invariata. Ripetere l'annullamento non cambia nulla."""
    row = _row(cur, capture_id, lock=True)
    if row["state"] == "REVIEW":
        cur.execute("UPDATE ingest.capture SET state = 'CANCELLED', revision = revision + 1, updated_at = now() "
                    "WHERE id = %s", (capture_id,))
    elif row["state"] != "CANCELLED":
        raise ApiError(409, ErrorCode.CAPTURE_CLOSED, "La proposta è già chiusa")
    return view(cur, capture_id)


def save_note(cur: psycopg.Cursor, capture_id: UUID) -> CaptureView:
    """«Salva come appunto» (ACQ10): il testo resta, nulla entra nel piano né in agenda."""
    row = _row(cur, capture_id, lock=True)
    if row["state"] == "NOTE":
        return view(cur, capture_id)
    _check_open(row, None)
    cur.execute("UPDATE ingest.capture SET state = 'NOTE', revision = revision + 1, updated_at = now() WHERE id = %s",
                (capture_id,))
    cur.execute("UPDATE ingest.capture_message SET status = 'SUPERSEDED' WHERE capture_id = %s AND status = 'PENDING'",
                (capture_id,))
    return view(cur, capture_id)


def delete_note(cur: psycopg.Cursor, capture_id: UUID) -> None:
    row = _row(cur, capture_id, lock=True)
    if row["state"] != "NOTE":
        raise ApiError(409, ErrorCode.CAPTURE_CLOSED, "Si eliminano solo gli appunti")
    cur.execute("DELETE FROM ingest.capture WHERE id = %s", (capture_id,))


# --- conferma unica (ACQ07) -------------------------------------------------------------------------------------------


def confirm(cur: psycopg.Cursor, household_id: UUID, capture_id: UUID, body: CaptureConfirm) -> CaptureView:
    """Applica in una sola transazione le righe selezionate. Ogni errore annulla tutto: zero scritture parziali."""
    row = _row(cur, capture_id, lock=True)
    _check_open(row, body.revision)
    items = list(row["items"] or [])
    by_id = {x["id"]: x for x in items}
    selected = list(dict.fromkeys(body.selected_ids))
    for item_id in selected:
        it = by_id.get(item_id)
        if it is None or it["state"] != "READY":
            raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Riga non selezionabile", fields=[item_id])
    ctx = load_context(cur, local_day(datetime.now(ROME)))
    created = completed = moved = linked = duplicates = deferred = 0
    commitment_ids: list[UUID] = []
    for it in sorted(items, key=_order):
        if it["id"] in selected:
            if it["action"] == "CREATE":
                if _now_duplicate(ctx, it):  # nel frattempo è arrivato in agenda (altra scheda)
                    duplicates += 1
                    continue
                draft_id = _insert_draft(cur, household_id, capture_id, it, deferred=False)
                _, c = drafts.confirm(cur, household_id, draft_id, 1)
                commitment_ids.append(c.id)
                created += 1
            elif it["action"] == "COMPLETE":
                commitment_ids.append(_complete_draft(cur, household_id, it))
                completed += 1
            elif it["action"] == "LINK":
                _link_commitment(cur, it)
                commitment_ids.append(UUID(it["target"]["id"]))
                linked += 1
            else:
                _move_commitment(cur, household_id, it)
                commitment_ids.append(UUID(it["target"]["id"]))
                moved += 1
        elif it["state"] == "DUPLICATE":
            duplicates += 1
        elif it["action"] == "CREATE" and it["state"] in ("NEEDS_CLARIFICATION", "QUESTION"):
            _insert_draft(cur, household_id, capture_id, it, deferred=True)  # resta in «Da chiarire»
            deferred += 1
    outcome = CaptureOutcome(created=created, completed=completed, moved=moved, linked=linked, duplicates=duplicates,
                             deferred=deferred, commitment_ids=commitment_ids)
    cur.execute("UPDATE ingest.capture SET state = 'APPLIED', outcome = %s, question = '[]', revision = revision + 1, "
                "applied_at = now(), updated_at = now() WHERE id = %s",
                (Jsonb(outcome.model_dump(mode="json", by_alias=True)), capture_id))
    log.info("acquisizione confermata: %d nuove, %d completate, %d spostate, %d già presenti, %d da chiarire",
             created, completed, moved, duplicates, deferred)
    return view(cur, capture_id)


def _now_duplicate(ctx: Context, it: dict) -> bool:
    return any(c["kind"] == it.get("kind") and _commitment_due(c) == it.get("due")
               and _same_task(it, c["kind"], c["subject"], c["title"], c["exercises"]) for c in ctx.commitments)


def _fields(it: dict) -> dict[str, Any]:
    return {"kind": it.get("kind"), "subject": it.get("subject"), "title": it.get("title"), "due": it.get("due"),
            "pages": it.get("pages"), "exercises": it.get("exercises")}


def _insert_draft(cur: psycopg.Cursor, household_id: UUID, capture_id: UUID, it: dict, *, deferred: bool) -> UUID:
    fields = _fields(it)
    provenance = {k: ("USER" if it["provenance"].get(k) == "USER" else "AI") for k, v in fields.items()
                  if v is not None}
    cur.execute("INSERT INTO ingest.draft (household_id, origin, capture_id, capture_item, fields, provenance, "
                "deferred_at) VALUES (%s, 'CAPTURE', %s, %s, %s, %s, CASE WHEN %s THEN now() END) RETURNING id",
                (household_id, capture_id, it["id"], Jsonb(fields), Jsonb(provenance), deferred))
    return cur.fetchone()["id"]


def _complete_draft(cur: psycopg.Cursor, household_id: UUID, it: dict) -> UUID:
    target = it["target"]
    draft_id = UUID(target["id"])
    row = drafts.get_row(cur, draft_id, lock=True)
    if row["status"] != "TO_CONFIRM" or row["version"] != target["version"]:
        raise ApiError(409, ErrorCode.CAPTURE_STALE, "La bozza è cambiata altrove: rivedi la proposta")
    fields = dict(row["fields"] or {})
    provenance = dict(row["provenance"] or {})
    for name, value in _fields(it).items():
        if value is not None and fields.get(name) != value:
            cur.execute("INSERT INTO ingest.draft_change (household_id, draft_id, field, had_value) "
                        "VALUES (%s, %s, %s, %s)", (household_id, draft_id, name, fields.get(name) is not None))
            fields[name] = value
            provenance[name] = "USER"
    cur.execute("UPDATE ingest.draft SET fields = %s, provenance = %s, deferred_at = NULL, version = version + 1, "
                "updated_at = now() WHERE id = %s", (Jsonb(fields), Jsonb(provenance), draft_id))
    _, c = drafts.confirm(cur, household_id, draft_id, target["version"] + 1)
    return c.id


def _link_commitment(cur: psycopg.Cursor, it: dict) -> None:
    target = it["target"]
    cid = UUID(target["id"])
    cur.execute("SELECT status, version FROM app.commitment WHERE id = %s FOR UPDATE", (cid,))
    c = cur.fetchone()
    if c is None or c["status"] != "ACTIVE" or c["version"] != target["version"]:
        raise ApiError(409, ErrorCode.CAPTURE_STALE, "L'impegno è cambiato altrove: rivedi la proposta")
    cur.execute("UPDATE app.commitment SET pages_from = %s, pages_to = %s, version = version + 1, updated_at = now() "
                "WHERE id = %s", (it["pages"]["from"], it["pages"]["to"], cid))


def _move_commitment(cur: psycopg.Cursor, household_id: UUID, it: dict) -> None:
    target = it["target"]
    cid = UUID(target["id"])
    cur.execute("SELECT status, version FROM app.commitment WHERE id = %s FOR UPDATE", (cid,))
    c = cur.fetchone()
    if c is None or c["status"] != "ACTIVE" or c["version"] != target["version"]:
        raise ApiError(409, ErrorCode.CAPTURE_STALE, "L'impegno è cambiato altrove: rivedi la proposta")
    due = _DUE.validate_python(it["due"])
    cur.execute("UPDATE app.commitment SET due_kind = %s, due_date = %s, due_time = %s, version = version + 1, "
                "updated_at = now() WHERE id = %s",
                (due.kind, getattr(due, "date", None), getattr(due, "time", None), cid))
    agenda.sync_preparation(cur, household_id, cid)  # nessuna ripianificazione automatica: solo la preparazione
