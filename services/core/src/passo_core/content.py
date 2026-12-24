"""Contenuti curati di fisica (B13, RF07, RF08): esercizi a passaggi con aiuti «Scheda Passo».

Il file è parte del pacchetto e si legge una volta sola. Il risultato atteso e le stringhe vietate servono
solo ai controlli: non escono mai dal core. Nessun aiuto di un esercizio può contenerne il risultato.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Annotated

from pydantic import Field

from passo_contracts.api import ErrorKind, Exercise, ExerciseSummary, HelpKind, Outcome, StudyStep
from passo_contracts.errors import ErrorCode, StrictModel

from .domain import grading
from .errors import ApiError

PACK = Path(__file__).resolve().parent / "content" / "fisica.json"
VARIANTS = PACK.with_name("varianti.json")
UNIT_TEXT = "il numero torna, ma l'unità è un multiplo diverso"
CURATED_KINDS = (HelpKind.REPHRASE, HelpKind.HINT, HelpKind.FORMULA, HelpKind.EXAMPLE)

Id = Annotated[str, Field(pattern=r"^[a-z0-9-]{2,40}$")]


class _Step(StrictModel):
    id: Id
    title: str
    prompt: str
    search: list[str] = Field(default_factory=list, max_length=8)  # termini per cercare nel materiale (B16)
    helps: dict[HelpKind, str]


class _Solution(StrictModel):
    value: float
    unit: str


class _Mistake(StrictModel):
    kind: ErrorKind
    value: float  # nell'unità della soluzione
    text: str  # completa «Può essere andata così: …»


class _Exercise(StrictModel):
    id: Id
    subject: str
    topic: str
    title: str
    statement: str
    answer: str
    solution: _Solution  # per la correzione (CR-003 I8): come answer, non esce mai dal core
    forbidden: list[str] = Field(min_length=1)
    steps: list[_Step] = Field(min_length=1, max_length=10)
    skill: Id | None = None  # abilità principale; il catalogo delle competenze deve dire lo stesso
    level: int = Field(default=1, ge=1, le=2)
    listed: bool = True  # falso: prova breve, si raggiunge solo dal prossimo passo
    mistakes: list[_Mistake] = Field(default_factory=list)


class _Variant(StrictModel):
    id: Id
    title: str
    statement: str
    value: float
    mistakes: list[_Mistake]


class _Family(StrictModel):
    """Problemi equivalenti: stessa abilità, stesso livello, stessi aiuti. Cambiano numeri e contesto."""

    skill: Id
    level: int
    unit: str
    symbol: str
    search: list[str]
    helps: dict[HelpKind, str]
    exercises: list[_Variant]


class _Variants(StrictModel):
    families: list[_Family]


class _Pack(StrictModel):
    version: str
    reviewedBy: str | None  # noqa: N815 (nome del file di contenuti)
    exercises: list[_Exercise]


def normalize(text: str) -> str:
    """Confronto robusto: minuscole, senza spazi, ² come 2, virgola decimale come punto."""
    t = unicodedata.normalize("NFKC", text).lower().replace("^", "").replace(",", ".")
    return re.sub(r"\s+", "", t)


def leaks(text: str, forbidden: list[str]) -> list[str]:
    norm = normalize(text)
    return [f for f in forbidden if normalize(f) in norm]


def _solution(ex: _Exercise) -> grading.Solution:
    return grading.Solution(ex.solution.value, ex.solution.unit,
                            mistakes=tuple((m.kind, m.value) for m in ex.mistakes))


def _short(f: _Family, v: _Variant) -> _Exercise:
    """Una prova breve ha un passaggio solo: gli aiuti ci sono, chiusi."""
    value = f"{v.value:g}".replace(".", ",")
    return _Exercise(
        id=v.id, subject="Fisica", topic="Seconda legge della dinamica", title=v.title, statement=v.statement,
        answer=f"{value} {f.unit}", solution=_Solution(value=v.value, unit=f.unit),
        forbidden=[f"{value} {f.unit}", f"{f.symbol} = {value}"], skill=f.skill, level=f.level, listed=False,
        mistakes=v.mistakes, steps=[_Step(id="risolvi", title="Risolvi", search=f.search, helps=f.helps,
                                          prompt="Trova il risultato, con la sua unità di misura.")])


@cache
def pack() -> _Pack:
    p = _Pack.model_validate(json.loads(PACK.read_text(encoding="utf-8")))
    families = _Variants.model_validate(json.loads(VARIANTS.read_text(encoding="utf-8"))).families
    p.exercises.extend(_short(f, v) for f in families for v in f.exercises)
    if len({ex.id for ex in p.exercises}) != len(p.exercises):
        raise ValueError("esercizi duplicati")
    for ex in p.exercises:
        for m in ex.mistakes:
            got = grading.grade(f"{m.value} {ex.solution.unit}", _solution(ex))
            if got.outcome is not Outcome.WRONG or got.error is not m.kind:
                raise ValueError(f"{ex.id}: errore tipico {m.kind} non distinguibile")
        ids = [s.id for s in ex.steps]
        if len(set(ids)) != len(ids):
            raise ValueError(f"{ex.id}: passaggi duplicati")
        if grading.grade(ex.answer, _solution(ex)).outcome is not Outcome.CORRECT:
            raise ValueError(f"{ex.id}: soluzione e risposta attesa non coincidono")
        for s in ex.steps:
            if set(s.helps) != set(CURATED_KINDS):
                raise ValueError(f"{ex.id}/{s.id}: aiuti curati incompleti")
            for kind, text in s.helps.items():
                if leaks(text, ex.forbidden):
                    raise ValueError(f"{ex.id}/{s.id}/{kind}: l'aiuto contiene il risultato")
    return p


def _find(exercise_id: str) -> _Exercise:
    for ex in pack().exercises:
        if ex.id == exercise_id:
            return ex
    raise ApiError(404, ErrorCode.UNKNOWN_EXERCISE, "Esercizio sconosciuto")


def steps_of(exercise_id: str) -> tuple[str, ...]:
    return tuple(s.id for s in _find(exercise_id).steps)


def summary(exercise_id: str) -> ExerciseSummary:
    e = _find(exercise_id)
    return ExerciseSummary(id=e.id, subject=e.subject, topic=e.topic, title=e.title, steps=len(e.steps))


def summaries() -> list[ExerciseSummary]:
    """L'elenco di Studio: senza le prove brevi."""
    return [summary(e.id) for e in pack().exercises if e.listed]


def level(exercise_id: str) -> int:
    return _find(exercise_id).level


def exercise(exercise_id: str) -> Exercise:
    e = _find(exercise_id)
    return Exercise(id=e.id, subject=e.subject, topic=e.topic, title=e.title, statement=e.statement,
                    steps=[StudyStep(id=s.id, title=s.title, prompt=s.prompt, helps=dict(s.helps)) for s in e.steps],
                    content_version=pack().version, reviewed=pack().reviewedBy is not None, skill_id=e.skill)


def grade(exercise_id: str, answer: str) -> grading.Grade:
    return grading.grade(answer, _solution(_find(exercise_id)))


def error_text(exercise_id: str, kind: ErrorKind) -> str:
    return next((m.text for m in _find(exercise_id).mistakes if m.kind is kind), UNIT_TEXT)


@dataclass(frozen=True)
class HintStep:
    exercise_id: str
    step_id: str
    prompt: str
    curated_hint: str
    search: tuple[str, ...]
    forbidden: tuple[str, ...]


def hint_step(exercise_id: str, step_id: str) -> HintStep:
    """Quanto serve all'indizio con fonte. Il risultato non esce: solo le stringhe vietate, per il controllo."""
    ex = _find(exercise_id)
    for s in ex.steps:
        if s.id == step_id:
            return HintStep(ex.id, s.id, s.prompt, s.helps[HelpKind.HINT], tuple(s.search), tuple(ex.forbidden))
    raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Passaggio sconosciuto", fields=["stepId"])


def step_title(exercise_id: str, step_id: str) -> str:
    for s in _find(exercise_id).steps:
        if s.id == step_id:
            return s.title
    return step_id
