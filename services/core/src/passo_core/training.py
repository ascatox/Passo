"""Allenamento 3-8-4 dentro Oggi (CR-003 I10): una proposta al giorno per l'obiettivo scelto, mai obbligatoria.

La proposta si ricalcola a ogni lettura dalle regole di I9 e dal piano accettato, che resta com'è. Si salva solo la
scelta dello studente («Inizia» o «Più tardi») con una copia del motivo: il giorno dopo si può ancora spiegare perché.
L'allenamento è una sessione di studio normale, con tre passaggi: pausa, ripresa e coda offline sono quelle di sempre.
"""

from __future__ import annotations

from datetime import date, time
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from passo_contracts.api import (
    Exercise,
    HelpKind,
    NextAction,
    PlanDay,
    SessionState,
    SessionView,
    SkillDecision,
    SkillRef,
    StudyStep,
    TrainingOffer,
    TrainingPhase,
    TrainingPlace,
    TrainingRecord,
    TrainingStatus,
    TrainingView,
)
from passo_contracts.errors import ErrorCode

from . import availability, content, learning, planning, profiles, study
from .availability import Interval, to_min, to_time
from .domain import training as rules
from .errors import ApiError

A = NextAction
S = TrainingStatus
STEPS = study.TRAINING_STEPS
# Le frasi di I9 parlano di una prova; qui dicono perché ha senso allenarsi oggi. Le altre valgono così come sono.
REASONS = {
    A.CLARIFY: "Nell'ultima prova c'è un punto da chiarire, quindi per ora non la conto. Intanto puoi allenarti.",
    A.INITIAL_CHECK: "Hai scelto questo obiettivo e ho ancora poche prove tue. Partiamo da un esempio svolto.",
    A.FIRST_EXERCISE: "Hai scelto questo obiettivo e ho ancora poche prove tue. Partiamo da un esempio svolto.",
    A.ASK_HOW: "L'ultima risposta era giusta, ma non so come ci sei arrivato. Un esercizio nuovo aiuta a capirlo.",
    A.ANOTHER_DAY: "L'ultima volta ci sei riuscito senza suggerimenti. Vediamo se ti viene anche oggi.",
}


def ready(cur: psycopg.Cursor) -> bool:
    """Il codice può arrivare in produzione prima della 0018: senza, Oggi resta quello di sempre."""
    cur.execute("SELECT to_regclass('app.training_decision') IS NOT NULL AS ready")
    row = cur.fetchone()
    return row is not None and bool(row["ready"])


def _place(plan: PlanDay, subject: str, now: time | None) -> TrainingPlace | None:
    active = plan.active
    if active is None and plan.candidates:
        return None  # prima il piano dei compiti: finché non è accettato non si sa che tempo resta
    names = {c.commitment_id: c.subject for c in plan.candidates}
    blocks = [rules.Slot(b.seq, to_min(b.start), to_min(b.end), b.type, b.state,
                         names.get(b.commitment_id) if b.commitment_id else None, b.label, b.deadline)
              for b in (active.blocks if active else [])]
    planned = {i.commitment_id for i in active.items} if active else set()
    urgent = bool(active and active.carry) or any(
        c.deadline is not None and c.deadline <= plan.day and c.commitment_id not in planned for c in plan.candidates)
    # Se resta fuori un compito da finire, il tempo libero è suo.
    free = [] if urgent else [Interval(to_min(i.start), to_min(i.end)) for i in plan.availability]
    grid = availability.GRID_MIN
    p = rules.place(plan.day, subject, blocks, free, brk=plan.break_minutes,
                    now=-(-to_min(now) // grid) * grid if now else 0)
    if p is None:
        return None
    return TrainingPlace(start=to_time(p.start), end=to_time(p.end), left_minutes=p.left, block_seq=p.seq,
                         plan_id=active.id if active and p.seq is not None else None, block_label=p.label)


def _final(skill: learning.SkillDef, d: SkillDecision, opened: dict) -> str:
    """Prova finale: quella scelta dalle regole. L'esercizio a quattro passaggi non sta in quattro minuti."""
    if d.exercise and d.exercise.id in skill.variants:
        return d.exercise.id
    return rules.pick([v for v in skill.variants if content.level(v) == d.level], opened)


def _stored(cur: psycopg.Cursor, profile_id: UUID, day: date) -> dict | None:
    cur.execute("SELECT d.*, s.state, s.active_seconds FROM app.training_decision d "
                "LEFT JOIN app.study_session s ON s.id = d.session_id WHERE d.profile_id = %s AND d.day = %s",
                (profile_id, day))
    return cur.fetchone()


def offer(cur: psycopg.Cursor, profile_id: UUID, day: date, now: time | None = None) -> TrainingOffer:
    profiles.get(cur, profile_id)  # 404 per un profilo di un'altra famiglia
    none = TrainingOffer(day=day, status=S.NONE)
    if not ready(cur) or day != learning.today().date():
        return none
    old = _stored(cur, profile_id, day)
    if old and old["session_id"]:
        saved = TrainingOffer.model_validate(old["offer"])
        done = old["state"] == SessionState.COMPLETED
        return saved.model_copy(update={
            "status": S.DONE if done else S.STARTED, "session_id": old["session_id"],
            "used_minutes": round(old["active_seconds"] / 60)})
    v = learning.view(cur, profile_id)
    goal = next((s for s in v.skills if v.goal and s.id == v.goal.skill_id), None)
    d = goal.decision if goal else None
    if goal is None or d is None or d.proposed_on > day:
        return none
    skill = learning.known(goal.id)
    if skill.example is None:
        return none
    plan = planning.day_view(cur, profile_id, day)
    place = _place(plan, skill.subject, now)
    base = none.model_copy(update={"skill": SkillRef(id=skill.id, title=skill.title), "subject": skill.subject})
    if place is None:
        if plan.active is None and plan.candidates:
            return none
        later = planning.first_free_day(cur, profile_id, day, rules.MINUTES)
        return base.model_copy(update={"status": S.NO_TIME, "suggested_day": later})
    return base.model_copy(update={
        "status": S.POSTPONED if old else S.PROPOSED, "minutes": rules.MINUTES, "place": place,
        "exercise_id": _final(skill, d, learning.opened(cur, profile_id)), "action": d.action, "rule": d.rule,
        "reason": REASONS.get(d.action, d.reason), "based_on": d.based_on, "policy_version": d.policy_version})


def _phases(skill: learning.SkillDef, guide: str, final: str) -> tuple[list[TrainingPhase], Exercise]:
    example = skill.example
    assert example is not None
    helps = [content.exercise(e).steps[0].helps for e in (guide, final)]
    done = content.exercise(final)
    show, together, alone = STEPS
    phases = [
        TrainingPhase(step_id=show, minutes=rules.PHASES[0], statement=example.statement, worked=example.worked),
        TrainingPhase(step_id=together, minutes=rules.PHASES[1], statement=content.exercise(guide).statement,
                      question="Che cosa conosci già, e che cosa devi trovare?"),
        TrainingPhase(step_id=alone, minutes=rules.PHASES[2], statement=done.statement,
                      question="Prima di controllare: il numero ti sembra ragionevole? L'unità è quella giusta?"),
    ]
    steps = [
        StudyStep(id=show, title="Ti mostro", prompt="Leggi l'esempio. C'è un solo passaggio che conta.",
                  helps={HelpKind.FORMULA: helps[0][HelpKind.FORMULA]}),
        StudyStep(id=together, title="Facciamolo insieme", prompt="Un esercizio simile. Chiedi un aiuto quando vuoi.",
                  helps=helps[0]),
        StudyStep(id=alone, title="Adesso prova tu", prompt="Un problema nuovo, con gli aiuti chiusi. Se ti servono, "
                                                             "ci sono.", helps=helps[1]),
    ]
    return phases, Exercise(id=final, subject=skill.subject, topic=done.topic, title=f"Allenamento: {skill.title}",
                            statement="Un esempio, un esercizio insieme e uno da provare.", steps=steps,
                            content_version=done.content_version, reviewed=done.reviewed, skill_id=skill.id)


def _save(cur: psycopg.Cursor, household_id: UUID, profile_id: UUID, o: TrainingOffer, session_id: UUID | None) -> None:
    assert o.skill is not None
    cur.execute(
        "INSERT INTO app.training_decision (household_id, profile_id, day, skill_id, status, offer, session_id) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (profile_id, day) DO UPDATE SET skill_id = EXCLUDED.skill_id, "
        "status = EXCLUDED.status, offer = EXCLUDED.offer, session_id = EXCLUDED.session_id, decided_at = now()",
        (household_id, profile_id, o.day, o.skill.id, "ACCEPTED" if session_id else "POSTPONED",
         Jsonb(o.model_dump(mode="json", by_alias=True)), session_id))


def _require_ready(cur: psycopg.Cursor) -> None:
    if not ready(cur):
        raise ApiError(503, ErrorCode.NOT_READY, "Migrazioni non applicate")


def postpone(cur: psycopg.Cursor, household_id: UUID, profile_id: UUID, day: date, now: time | None) -> TrainingOffer:
    """«Più tardi»: resta il piano di prima e per oggi la proposta non torna da sola."""
    profiles.get(cur, profile_id, lock=True)
    _require_ready(cur)
    o = offer(cur, profile_id, day, now)
    if o.status is S.PROPOSED:
        _save(cur, household_id, profile_id, o, None)
        return o.model_copy(update={"status": S.POSTPONED})
    if o.status is not S.POSTPONED:
        raise ApiError(409, ErrorCode.TRAINING_STALE, "La proposta di oggi è cambiata")
    return o


def start(cur: psycopg.Cursor, household_id: UUID, profile_id: UUID, day: date, exercise_id: str,
          now: time | None) -> SessionView:
    """«Inizia». Il blocco del piano non passa a «in corso» e non si conclude: è del compito, non dell'allenamento."""
    profiles.get(cur, profile_id, lock=True)  # serializza gli avvii dello stesso profilo, come study.start
    _require_ready(cur)
    cur.execute("SELECT 1 FROM app.study_session WHERE profile_id = %s AND state <> 'COMPLETED'", (profile_id,))
    if cur.fetchone():
        raise ApiError(409, ErrorCode.SESSION_OPEN, "C'è già una sessione aperta: riprendila o concludila")
    o = offer(cur, profile_id, day, now)
    if o.status not in (S.PROPOSED, S.POSTPONED) or o.exercise_id != exercise_id:
        raise ApiError(409, ErrorCode.TRAINING_STALE, "La proposta di oggi è cambiata")
    assert o.skill and o.place and o.reason
    skill = learning.known(o.skill.id)
    same_level = [v for v in skill.variants if content.level(v) == content.level(exercise_id)]
    guide = rules.pick(same_level, learning.opened(cur, profile_id), exclude=exercise_id)
    phases, ex = _phases(skill, guide, exercise_id)
    explanation = None
    if o.action is A.CHANGE_EXPLANATION:
        d = next(s.decision for s in learning.view(cur, profile_id).skills if s.id == skill.id)
        explanation = d.explanation if d else None
    view = TrainingView(skill=o.skill, reason=o.reason, minutes=o.minutes, phases=phases, exercise=ex, place=o.place,
                        explanation=explanation)
    cur.execute("INSERT INTO app.study_session (household_id, profile_id, exercise_id, current_step, training, "
                "guide_exercise_id) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (household_id, profile_id, exercise_id, STEPS[0], Jsonb(view.model_dump(mode="json", by_alias=True)),
                 guide))
    row = cur.fetchone()
    assert row is not None
    _save(cur, household_id, profile_id, o, row["id"])
    return study.view(cur, row["id"])


def records(cur: psycopg.Cursor, profile_id: UUID, skill_id: str) -> list[TrainingRecord]:
    """Le ultime scelte su un'abilità, con il motivo di allora."""
    if not ready(cur):
        return []
    cur.execute("SELECT d.*, s.state, s.active_seconds FROM app.training_decision d "
                "LEFT JOIN app.study_session s ON s.id = d.session_id WHERE d.profile_id = %s AND d.skill_id = %s "
                "ORDER BY d.day DESC LIMIT 10", (profile_id, skill_id))
    out = []
    for r in cur.fetchall():
        o = TrainingOffer.model_validate(r["offer"])
        assert o.reason and o.rule and o.policy_version and o.exercise_id
        status = S.POSTPONED if r["session_id"] is None else (
            S.DONE if r["state"] == SessionState.COMPLETED else S.STARTED)
        out.append(TrainingRecord(
            day=r["day"], status=status, reason=o.reason, rule=o.rule, policy_version=o.policy_version,
            based_on=o.based_on, minutes=round((r["active_seconds"] or 0) / 60), session_id=r["session_id"],
            exercise_title=content.summary(o.exercise_id).title))
    return out
