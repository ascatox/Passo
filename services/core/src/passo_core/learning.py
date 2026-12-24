"""Profilo e competenze (CR-003 I7): catalogo delle abilità e obiettivo scelto dallo studente.

Il catalogo è un file del pacchetto. Ogni abilità nomina l'esercizio che la allena: l'associazione è scritta a mano,
mai dedotta dalla materia, e un esercizio non mappato (o una consegna sul libro) resta senza abilità.
L'obiettivo è una preferenza, uno per profilo. Lo storico (I8) elenca i tentativi e li conta senza percentuali né
stime. Il prossimo passo (I9) si ricalcola a ogni lettura con le regole di domain/adapt.py: non si salva, quindi una
rettifica o una cancellazione lo cambia subito.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from functools import cache
from graphlib import TopologicalSorter
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

import psycopg
from pydantic import Field

from passo_contracts.api import (
    AttemptView,
    Autonomy,
    ErrorKind,
    LearningGoal,
    LearningView,
    NextAction,
    Outcome,
    Prerequisite,
    Skill,
    SkillAttempt,
    SkillCheck,
    SkillCounts,
    SkillDecision,
    SkillHistory,
    SkillRef,
    SkillStatus,
)
from passo_contracts.errors import ErrorCode, StrictModel

from . import content, profiles, study
from .content import Id
from .domain import adapt
from .errors import ApiError

CATALOG = Path(__file__).resolve().parent / "content" / "competenze.json"
POLICY = adapt.Policy()
A = NextAction
REASONS = {
    A.CLARIFY: "C'è un punto da chiarire nell'ultima prova. Finché non lo sistemi non la conto.",
    A.INITIAL_CHECK: "Non ho ancora prove tue su questa abilità. Due domande brevi bastano per scegliere da "
                     "dove partire.",
    A.FIRST_EXERCISE: "Hai saltato la prova iniziale. Puoi cominciare dall'esercizio diviso in passaggi.",
    A.CHANGE_EXPLANATION: "Lo stesso errore è tornato in due giorni diversi. Proviamo a guardarlo in un altro modo, "
                          "senza aumentare la difficoltà.",
    A.ANOTHER_EXAMPLE: "L'ultima risposta non tornava. Ti propongo un esercizio diverso, della stessa difficoltà.",
    A.HINTS_CLOSED: "L'ultima risposta era giusta, con un aiuto. Prova un esercizio simile con gli aiuti chiusi: se ti "
                    "servono, ci sono.",
    A.ASK_HOW: "L'ultima risposta era giusta, ma non so come ci sei arrivato. Dimmelo, oppure fai una breve verifica.",
    A.CHALLENGE: "Ci sei riuscito senza suggerimenti in giorni diversi. Se ti va, c'è una sfida più difficile: conta a "
                 "parte e non toglie nulla.",
    A.CHANGE_CONTEXT: "Ci riesci senza suggerimenti anche con gli esercizi più difficili. Prova con una "
                      "situazione diversa.",
    A.BACK_TO_LEVEL: "La sfida conta a parte: il livello che hai raggiunto resta. Riprendi con un esercizio di quel "
                     "livello.",
    A.ANOTHER_DAY: "Ci sei riuscito senza suggerimenti. Riprova con un esercizio simile in un altro giorno.",
}


class Example(StrictModel):
    """Esempio svolto per «Ti mostro» (I10): non è un esercizio e non entra in nessun conteggio."""

    statement: str
    worked: list[str] = Field(min_length=1, max_length=4)


class SkillDef(StrictModel):
    id: Id
    version: int = Field(ge=1)
    subject: str
    title: str
    description: str
    prerequisites: list[Id]
    exerciseId: Id | None  # noqa: N815 (nome del file di contenuti)
    variants: list[Id]  # prove brevi, di ogni livello
    challengePrerequisite: Id | None  # noqa: N815 (da verificare prima della sfida)
    otherWays: dict[ErrorKind, str]  # noqa: N815 (spiegazione diversa per ogni errore riconoscibile)
    example: Example | None

    def exercises(self) -> list[str]:
        return [*self.variants, *([self.exerciseId] if self.exerciseId else [])]


class SkillCatalog(StrictModel):
    version: str
    skills: list[SkillDef]


def _spec(s: SkillDef) -> adapt.SkillSpec:
    pools: dict[int, list[str]] = {}
    for e in s.exercises():
        pools.setdefault(content.level(e), []).append(e)
    return adapt.SkillSpec(pools, s.exerciseId or s.variants[0])


def validate(c: SkillCatalog) -> SkillCatalog:
    """ID unici, prerequisiti noti e senza cicli, esercizi esistenti della stessa materia e con una sola abilità."""
    by_id = {s.id: s for s in c.skills}
    if len(by_id) != len(c.skills):
        raise ValueError("abilità duplicate")
    for s in c.skills:
        if unknown := {*s.prerequisites, *([s.challengePrerequisite] if s.challengePrerequisite else [])} - set(by_id):
            raise ValueError(f"{s.id}: prerequisiti sconosciuti {sorted(unknown)}")
    TopologicalSorter({s.id: s.prerequisites for s in c.skills}).prepare()  # CycleError è un ValueError
    known = {e.id: e for e in content.pack().exercises}
    linked = [e for s in c.skills for e in s.exercises()]
    if len(set(linked)) != len(linked):
        raise ValueError("un esercizio ha una sola abilità principale")
    for s in c.skills:
        for eid in s.exercises():
            if eid not in known or known[eid].subject != s.subject:
                raise ValueError(f"{s.id}: esercizio {eid} assente o di un'altra materia")
            if known[eid].skill != s.id:
                raise ValueError(f"{eid}: l'esercizio dichiara un'altra abilità")
            if s.exerciseId and (missing := {m.kind for m in known[eid].mistakes} - set(s.otherWays)):
                raise ValueError(f"{s.id}: manca la spiegazione per {sorted(missing)}")
        for text in s.otherWays.values():
            if any(content.leaks(text, known[eid].forbidden) for eid in s.exercises()):
                raise ValueError(f"{s.id}: la spiegazione contiene un risultato")
        shown = " ".join([s.example.statement, *s.example.worked]) if s.example else ""
        if any(content.leaks(shown, known[eid].forbidden) for eid in s.exercises()):
            raise ValueError(f"{s.id}: l'esempio contiene il risultato di un esercizio")
        by_level = [sum(content.level(v) == n for v in s.variants) for n in _spec(s).pools]
        if s.example and min(by_level) < 2:
            raise ValueError(f"{s.id}: per un allenamento servono due esercizi brevi per livello")
        if s.exerciseId and len(_spec(s).pools.get(1, ())) < POLICY.check_questions:
            raise ValueError(f"{s.id}: servono almeno {POLICY.check_questions} esercizi equivalenti")
    return c


@cache
def catalog() -> SkillCatalog:
    return validate(SkillCatalog.model_validate(json.loads(CATALOG.read_text(encoding="utf-8"))))


def _status(tried: list[bool]) -> SkillStatus:
    """Un elemento per ogni esercizio dell'abilità già aperto: vero se c'è almeno un tentativo."""
    if not tried:
        return SkillStatus.TO_TRY
    return SkillStatus.ATTEMPTED if any(tried) else SkillStatus.OPENED


def count(attempts: list[SkillAttempt]) -> SkillCounts:
    """Conteggi su una prova per sessione: il primo tentativo valutato. I successivi restano nello storico."""
    done = [a.attempt for a in attempts if a.counted]
    right = [a for a in done if a.outcome is Outcome.CORRECT]
    unknown = sum(a.autonomy is Autonomy.UNKNOWN for a in done)
    assessed = {a.session_id for a in attempts if a.counted}
    attempts = [a for a in attempts if not a.guided]
    return SkillCounts(
        assessed=len(done), correct=len(right), partial=sum(a.outcome is Outcome.PARTIAL for a in done),
        wrong=sum(a.outcome is Outcome.WRONG for a in done), autonomy_known=len(done) - unknown,
        correct_alone=sum(a.autonomy is Autonomy.ALONE for a in right),
        correct_with_tools=sum(a.autonomy is Autonomy.ALLOWED_TOOLS for a in right), autonomy_unknown=unknown,
        not_assessed=len({a.session_id for a in attempts} - assessed))


def known(skill_id: str) -> SkillDef:
    skill = next((s for s in catalog().skills if s.id == skill_id), None)
    if skill is None:
        raise ApiError(404, ErrorCode.UNKNOWN_SKILL, "Abilità sconosciuta")
    return skill


def _attempts(cur: psycopg.Cursor, profile_id: UUID, exercises: list[str]) -> list[tuple[dict, AttemptView]]:
    cols = ", ".join(f"a.{c.strip()}" for c in study.ATTEMPT_COLUMNS.split(","))
    cur.execute(f"SELECT {cols}, a.session_id, to_jsonb(a)->>'step_id' AS step_id, s.exercise_id, "  # noqa: S608
                "s.started_at, s.training, s.guide_exercise_id FROM app.attempt a JOIN "
                f"(SELECT id, exercise_id, started_at, {study.TRAINING_COLUMNS} FROM app.study_session "
                "WHERE profile_id = %s AND exercise_id = ANY(%s)) s ON s.id = a.session_id "
                "ORDER BY s.started_at, s.id, a.ordinal", (profile_id, exercises))
    return [(r, study.attempt_view(r, r)) for r in cur.fetchall()]


def _trials(rows: list[tuple[dict, AttemptView]]) -> dict[UUID, adapt.Trial]:
    """Una prova per sessione: il primo tentativo valutato, o l'ultimo da sistemare se non ce n'è."""
    out: dict[UUID, adapt.Trial] = {}
    for r, a in rows:
        if study.guided(r, a.step_id):
            continue  # fatto insieme: non dice se ci riesce da solo
        old = out.get(r["session_id"])
        if old is None or old.outcome is Outcome.NOT_ASSESSED:
            out[r["session_id"]] = adapt.Trial(
                session_id=str(r["session_id"]), attempt_id=str(a.id), exercise_id=r["exercise_id"], day=a.local_date,
                at=a.at, level=content.level(r["exercise_id"]), outcome=a.outcome, autonomy=a.autonomy,
                to_clarify=a.to_clarify, error=a.error_kind if a.error_confirmed else None)
    return out


def today() -> datetime:
    return datetime.now(UTC).astimezone(ZoneInfo(study.DEFAULT_ZONE))


def _decisions(cur: psycopg.Cursor, profile_id: UUID, opened: dict[str, datetime]) -> dict[str, SkillDecision]:
    c = catalog()
    now = today()
    rows = _attempts(cur, profile_id, [e for s in c.skills for e in s.exercises()])
    cur.execute("SELECT skill_id, started_at, ended_at FROM app.skill_check WHERE profile_id = %s", (profile_id,))
    checks = {r["skill_id"]: r for r in cur.fetchall()}
    skills = {s.id: s for s in c.skills}

    def prerequisite(ids: list[str]) -> Prerequisite | None:
        """Il primo prerequisito mai riuscito, con una domanda breve."""
        for p in (skills[i] for i in ids):
            if not any(a.outcome is Outcome.CORRECT for r, a in rows if r["exercise_id"] in p.exercises()):
                pick = min(p.variants, key=lambda e: (e in opened, p.variants.index(e)))
                return Prerequisite(skill=SkillRef(id=p.id, title=p.title), exercise=content.summary(pick))
        return None

    out: dict[str, SkillDecision] = {}
    for s in c.skills:
        if s.exerciseId is None:
            continue
        mine = [(r, a) for r, a in rows if r["exercise_id"] in s.exercises()]
        trials = _trials(mine)
        ck = checks.get(s.id)
        started = {r["session_id"]: r["started_at"] for r, _ in mine}
        check = adapt.Check() if ck is None else adapt.Check(
            active=ck["ended_at"] is None and ck["started_at"].astimezone(now.tzinfo).date() == now.date(),
            ended=ck["ended_at"] is not None,
            answered=sum(started[i] >= ck["started_at"] for i in trials))
        d = adapt.decide(adapt.History(trials.values(), opened, check), _spec(s), POLICY, now.date())
        before = None
        if d.action is A.CHANGE_EXPLANATION:
            units = d.error in (ErrorKind.UNIT_MULTIPLE, ErrorKind.UNIT_NOT_CONVERTED)
            before = prerequisite(["fis-controllare-unita"] if units else s.prerequisites)
        elif d.action is A.CHALLENGE and s.challengePrerequisite:
            before = prerequisite([s.challengePrerequisite])
        out[s.id] = SkillDecision(
            action=d.action, rule=d.rule, reason=REASONS[d.action], proposed_on=d.proposed_on, level=d.level,
            exercise=content.summary(d.exercise_id) if d.exercise_id else None,
            based_on=[UUID(x) for x in d.based_on], policy_version=POLICY.version,
            session_id=UUID(d.session_id) if d.session_id else None,
            explanation=s.otherWays.get(d.error) if d.error else None, prerequisite=before,
            check=SkillCheck(question=d.question, total=POLICY.check_questions, started=check.active)
            if d.question else None)
    return out


def set_check(cur: psycopg.Cursor, household_id: UUID, profile_id: UUID, skill_id: str, active: bool) -> LearningView:
    """Inizia, salta o chiude la prova iniziale. Ripetere la stessa scelta nello stesso giorno non cambia nulla."""
    profiles.get(cur, profile_id)
    if known(skill_id).exerciseId is None:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Questa abilità non ha una prova iniziale", fields=["skillId"])
    cur.execute(
        "INSERT INTO app.skill_check AS c (profile_id, household_id, skill_id, ended_at) "
        "VALUES (%s, %s, %s, CASE WHEN %s THEN NULL ELSE now() END) ON CONFLICT (profile_id, skill_id) DO UPDATE SET "
        "started_at = CASE WHEN EXCLUDED.ended_at IS NULL THEN now() ELSE c.started_at END, "
        "ended_at = EXCLUDED.ended_at "
        "WHERE (c.ended_at IS NULL) <> (EXCLUDED.ended_at IS NULL) OR (EXCLUDED.ended_at IS NULL "
        "AND (c.started_at AT TIME ZONE %s)::date < (now() AT TIME ZONE %s)::date)",
        (profile_id, household_id, skill_id, active, study.DEFAULT_ZONE, study.DEFAULT_ZONE))
    return view(cur, profile_id)


def history(cur: psycopg.Cursor, profile_id: UUID, skill_id: str) -> SkillHistory:
    profiles.get(cur, profile_id)
    skill = known(skill_id)
    out: list[SkillAttempt] = []
    counted: set[UUID] = set()
    for r, a in _attempts(cur, profile_id, skill.exercises()):
        challenge = content.level(r["exercise_id"]) > 1
        guided = study.guided(r, a.step_id)
        first = (not guided and not challenge and a.outcome is not Outcome.NOT_ASSESSED
                 and r["session_id"] not in counted)
        if first:
            counted.add(r["session_id"])
        title = content.summary(study.exercise_of(r, a.step_id)).title
        out.append(SkillAttempt(session_id=r["session_id"], exercise_title=title, counted=first,
                                challenge=challenge and not guided, guided=guided, attempt=a))
    return SkillHistory(profile_id=profile_id, skill_id=skill_id, counts=count(out), attempts=out[::-1][:50])


def opened(cur: psycopg.Cursor, profile_id: UUID) -> dict[str, datetime]:
    """Ultima apertura di ogni esercizio, compresi quelli fatti insieme negli allenamenti."""
    cur.execute(f"SELECT exercise_id, started_at, {study.TRAINING_COLUMNS} FROM app.study_session "  # noqa: S608
                "WHERE profile_id = %s ORDER BY started_at", (profile_id,))
    return {e: r["started_at"] for r in cur.fetchall() for e in (r["exercise_id"], r["guide_exercise_id"]) if e}


def view(cur: psycopg.Cursor, profile_id: UUID) -> LearningView:
    profiles.get(cur, profile_id)  # 404 per un profilo di un'altra famiglia
    c = catalog()
    titles = {s.id: s.title for s in c.skills}
    ready = study.attempts_ready(cur)
    if ready:
        cur.execute("SELECT s.exercise_id, bool_or(a.id IS NOT NULL) AS tried "
                    "FROM app.study_session s LEFT JOIN app.attempt a ON a.session_id = s.id "
                    "WHERE s.profile_id = %s GROUP BY 1", (profile_id,))
    else:
        cur.execute("SELECT exercise_id, false AS tried FROM app.study_session "
                    "WHERE profile_id = %s GROUP BY 1", (profile_id,))
    seen = {r["exercise_id"]: r for r in cur.fetchall()}
    decisions = _decisions(cur, profile_id, opened(cur, profile_id)) if ready else {}
    cur.execute("SELECT skill_id, chosen_at FROM app.learning_goal WHERE profile_id = %s", (profile_id,))
    row = cur.fetchone()
    # Un'abilità tolta dal catalogo non si può più mostrare: per lo studente è come non avere un obiettivo.
    goal = LearningGoal.model_validate(row) if row and row["skill_id"] in titles else None
    return LearningView(
        profile_id=profile_id, catalog_version=c.version, goal=goal,
        skills=[Skill(id=s.id, version=s.version, subject=s.subject, title=s.title, description=s.description,
                      prerequisites=[SkillRef(id=p, title=titles[p]) for p in s.prerequisites],
                      exercise=content.summary(s.exerciseId) if s.exerciseId else None,
                      reviewed=content.pack().reviewedBy is not None,
                      status=_status([seen[e]["tried"] for e in s.exercises() if e in seen]),
                      decision=decisions.get(s.id))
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
