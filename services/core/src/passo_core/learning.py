"""Profilo e competenze (CR-003 I7): catalogo delle abilità e obiettivo scelto dallo studente.

Il catalogo è un file del pacchetto. Ogni abilità nomina l'esercizio che la allena: l'associazione è scritta a mano,
mai dedotta dalla materia, e un esercizio non mappato (o una consegna sul libro) resta senza abilità.
L'obiettivo è una preferenza, uno per profilo. Lo storico (I8) elenca i tentativi e li conta senza percentuali né
stime; le proposte arrivano con I9.
"""

from __future__ import annotations

import json
from functools import cache
from graphlib import TopologicalSorter
from pathlib import Path
from uuid import UUID

import psycopg
from pydantic import Field

from passo_contracts.api import (
    Autonomy,
    LearningGoal,
    LearningView,
    Outcome,
    Skill,
    SkillAttempt,
    SkillCounts,
    SkillHistory,
    SkillRef,
    SkillStatus,
)
from passo_contracts.errors import ErrorCode, StrictModel

from . import content, profiles, study
from .content import Id
from .errors import ApiError

CATALOG = Path(__file__).resolve().parent / "content" / "competenze.json"


class SkillDef(StrictModel):
    id: Id
    version: int = Field(ge=1)
    subject: str
    title: str
    description: str
    prerequisites: list[Id]
    exerciseId: Id | None  # noqa: N815 (nome del file di contenuti)


class SkillCatalog(StrictModel):
    version: str
    skills: list[SkillDef]


def validate(c: SkillCatalog) -> SkillCatalog:
    """ID unici, prerequisiti noti e senza cicli, esercizi esistenti della stessa materia e con una sola abilità."""
    by_id = {s.id: s for s in c.skills}
    if len(by_id) != len(c.skills):
        raise ValueError("abilità duplicate")
    for s in c.skills:
        if unknown := set(s.prerequisites) - set(by_id):
            raise ValueError(f"{s.id}: prerequisiti sconosciuti {sorted(unknown)}")
    TopologicalSorter({s.id: s.prerequisites for s in c.skills}).prepare()  # CycleError è un ValueError
    subjects = {e.id: e.subject for e in content.summaries()}
    linked = [s for s in c.skills if s.exerciseId]
    for s in linked:
        if subjects.get(s.exerciseId) != s.subject:
            raise ValueError(f"{s.id}: esercizio {s.exerciseId} assente o di un'altra materia")
    if len({s.exerciseId for s in linked}) != len(linked):
        raise ValueError("un esercizio ha una sola abilità principale")
    return c


@cache
def catalog() -> SkillCatalog:
    return validate(SkillCatalog.model_validate(json.loads(CATALOG.read_text(encoding="utf-8"))))


def _status(tried: bool | None) -> SkillStatus:
    return {None: SkillStatus.TO_TRY, False: SkillStatus.OPENED, True: SkillStatus.ATTEMPTED}[tried]


def count(attempts: list[SkillAttempt]) -> SkillCounts:
    """Conteggi su una prova per sessione: il primo tentativo valutato. I successivi restano nello storico."""
    done = [a.attempt for a in attempts if a.counted]
    right = [a for a in done if a.outcome is Outcome.CORRECT]
    unknown = sum(a.autonomy is Autonomy.UNKNOWN for a in done)
    assessed = {a.session_id for a in attempts if a.counted}
    return SkillCounts(
        assessed=len(done), correct=len(right), partial=sum(a.outcome is Outcome.PARTIAL for a in done),
        wrong=sum(a.outcome is Outcome.WRONG for a in done), autonomy_known=len(done) - unknown,
        correct_alone=sum(a.autonomy is Autonomy.ALONE for a in right),
        correct_with_tools=sum(a.autonomy is Autonomy.ALLOWED_TOOLS for a in right), autonomy_unknown=unknown,
        not_assessed=len({a.session_id for a in attempts} - assessed))


def history(cur: psycopg.Cursor, profile_id: UUID, skill_id: str) -> SkillHistory:
    profiles.get(cur, profile_id)
    skill = next((s for s in catalog().skills if s.id == skill_id), None)
    if skill is None:
        raise ApiError(404, ErrorCode.UNKNOWN_SKILL, "Abilità sconosciuta")
    out: list[SkillAttempt] = []
    if skill.exerciseId:
        title = content.exercise(skill.exerciseId).title
        cur.execute("SELECT a.*, s.exercise_id FROM app.attempt a JOIN app.study_session s ON s.id = a.session_id "
                    "WHERE s.profile_id = %s AND s.exercise_id = %s ORDER BY s.started_at, s.id, a.ordinal",
                    (profile_id, skill.exerciseId))
        counted: set[UUID] = set()
        for r in cur.fetchall():
            a = study.attempt_view(r)
            first = a.outcome is not Outcome.NOT_ASSESSED and r["session_id"] not in counted
            if first:
                counted.add(r["session_id"])
            out.append(SkillAttempt(session_id=r["session_id"], exercise_title=title, counted=first, attempt=a))
    return SkillHistory(profile_id=profile_id, skill_id=skill_id, counts=count(out), attempts=out[::-1][:50])


def view(cur: psycopg.Cursor, profile_id: UUID) -> LearningView:
    profiles.get(cur, profile_id)  # 404 per un profilo di un'altra famiglia
    c = catalog()
    titles = {s.id: s.title for s in c.skills}
    exercises = {e.id: e for e in content.summaries()}
    if study.attempts_ready(cur):
        cur.execute("SELECT s.exercise_id, bool_or(a.id IS NOT NULL) AS tried FROM app.study_session s "
                    "LEFT JOIN app.attempt a ON a.session_id = s.id WHERE s.profile_id = %s GROUP BY 1", (profile_id,))
    else:
        cur.execute("SELECT DISTINCT exercise_id, false AS tried FROM app.study_session WHERE profile_id = %s",
                    (profile_id,))
    tried = {r["exercise_id"]: r["tried"] for r in cur.fetchall()}
    cur.execute("SELECT skill_id, chosen_at FROM app.learning_goal WHERE profile_id = %s", (profile_id,))
    row = cur.fetchone()
    # Un'abilità tolta dal catalogo non si può più mostrare: per lo studente è come non avere un obiettivo.
    goal = LearningGoal.model_validate(row) if row and row["skill_id"] in titles else None
    return LearningView(
        profile_id=profile_id, catalog_version=c.version, goal=goal,
        skills=[Skill(id=s.id, version=s.version, subject=s.subject, title=s.title, description=s.description,
                      prerequisites=[SkillRef(id=p, title=titles[p]) for p in s.prerequisites],
                      exercise=exercises[s.exerciseId] if s.exerciseId else None,
                      reviewed=content.pack().reviewedBy is not None,
                      status=_status(tried.get(s.exerciseId)))
                for s in c.skills])


def set_goal(cur: psycopg.Cursor, household_id: UUID, profile_id: UUID, skill_id: str) -> LearningView:
    """Un obiettivo per profilo: scegliere un'altra abilità lo sostituisce, ripetere la stessa scelta non cambia
    nulla. Serve un esercizio collegato, altrimenti «Inizia» non porterebbe da nessuna parte."""
    profiles.get(cur, profile_id)
    skill = next((s for s in catalog().skills if s.id == skill_id), None)
    if skill is None:
        raise ApiError(422, ErrorCode.UNKNOWN_SKILL, "Abilità sconosciuta", fields=["skillId"])
    if skill.exerciseId is None:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Questa abilità non ha ancora un esercizio",
                       fields=["skillId"])
    cur.execute("INSERT INTO app.learning_goal AS g (profile_id, household_id, skill_id, skill_version) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT (profile_id) DO UPDATE SET skill_id = EXCLUDED.skill_id, "
                "skill_version = EXCLUDED.skill_version, chosen_at = now() WHERE g.skill_id <> EXCLUDED.skill_id",
                (profile_id, household_id, skill.id, skill.version))
    return view(cur, profile_id)


def clear_goal(cur: psycopg.Cursor, profile_id: UUID) -> LearningView:
    profiles.get(cur, profile_id)
    cur.execute("DELETE FROM app.learning_goal WHERE profile_id = %s", (profile_id,))
    return view(cur, profile_id)
