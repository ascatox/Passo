"""CR-003 I9 · AL07 (sequenza della sezione 6), AL08 (errore ripetuto e rettifica), AL09 (ordine e determinismo)."""

from __future__ import annotations

import random
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from passo_contracts.api import Autonomy as Au
from passo_contracts.api import ErrorKind as E
from passo_contracts.api import NextAction as A
from passo_contracts.api import Outcome as O
from passo_core.domain.adapt import Check, History, Policy, SkillSpec, Trial, decide

SKILL = SkillSpec({1: ["v1", "v2", "v3", "guidato"], 2: ["s1", "s2"]}, "guidato")
D1 = date(2026, 12, 14)
OK, TOOL, HINT, UNK = (O.CORRECT, Au.ALONE), (O.CORRECT, Au.ALLOWED_TOOLS), (O.CORRECT, Au.WITH_HINT), \
    (O.CORRECT, Au.UNKNOWN)
BAD, HALF, TODO = (O.WRONG, Au.ALONE), (O.PARTIAL, Au.ALONE), (O.NOT_ASSESSED, Au.UNKNOWN)


def day(n: int) -> date:
    return D1 + timedelta(days=n - 1)


def trials(*rows: tuple) -> list[Trial]:
    """(giorno, (esito, autonomia)[, livello[, errore confermato]])"""
    out = []
    for i, (n, (outcome, autonomy), *rest) in enumerate(rows):
        out.append(Trial(f"s{i}", f"a{i}", f"e{i}", day(n), datetime(2026, 12, 13 + n, 15, i, tzinfo=UTC),
                         rest[0] if rest else 1, outcome, autonomy, error=rest[1] if len(rest) > 1 else None))
    return out


def run(rows: list[Trial], on: int, **kw):
    return decide(History(rows, **kw), SKILL, Policy(), day(on))


def test_al07_section_6_sequence() -> None:
    assert run([], 1).action is A.INITIAL_CHECK
    d1 = run(trials((1, HINT)), 1)
    assert (d1.action, d1.rule, d1.proposed_on) == (A.HINTS_CLOSED, 5, day(2))
    d2 = run(trials((1, HINT), (2, TOOL)), 2)
    assert (d2.action, d2.rule, d2.proposed_on) == (A.ANOTHER_DAY, 8, day(3))
    d3 = run(trials((1, HINT), (2, TOOL), (3, OK)), 3)
    assert (d3.action, d3.rule, d3.level, d3.exercise_id) == (A.CHALLENGE, 7, 2, "s1")
    assert d3.based_on == ("a1", "a2")


def test_al07_missing_autonomy_and_same_day_do_not_unlock_the_challenge() -> None:
    assert run(trials((1, HINT), (2, UNK)), 2).action is A.ASK_HOW
    assert run(trials((1, HINT), (2, UNK), (3, OK)), 3).action is A.ANOTHER_DAY
    assert run(trials((1, OK), (2, UNK), (3, OK)), 3).action is A.ANOTHER_DAY
    assert run(trials((1, HINT), (2, OK), (2, OK)), 2).action is A.ANOTHER_DAY  # due successi nello stesso giorno
    assert run(trials((1, HINT), (2, OK), (2, OK), (3, OK)), 3).action is A.CHALLENGE


@pytest.mark.parametrize(("rows", "action", "rule", "wait"), [
    ([(1, TODO)], A.CLARIFY, 1, 0),
    ([(1, OK), (2, TODO)], A.CLARIFY, 1, 0),
    ([(1, TODO), (2, BAD)], A.ANOTHER_EXAMPLE, 4, 1),  # quella vecchia non blocca più
    ([(1, BAD, 1, E.INVERTED), (2, BAD, 1, E.INVERTED)], A.CHANGE_EXPLANATION, 3, 1),
    ([(1, BAD, 1, E.INVERTED), (2, OK), (3, BAD, 1, E.INVERTED)], A.CHANGE_EXPLANATION, 3, 1),
    ([(1, BAD, 1, E.INVERTED), (2, OK), (3, OK), (4, BAD, 1, E.INVERTED)], A.ANOTHER_EXAMPLE, 4, 1),
    ([(1, BAD, 1, E.INVERTED), (1, BAD, 1, E.INVERTED)], A.ANOTHER_EXAMPLE, 4, 1),  # stesso giorno
    ([(1, BAD, 1, E.INVERTED), (2, BAD, 1, E.WRONG_OPERATION)], A.ANOTHER_EXAMPLE, 4, 1),
    ([(1, BAD), (2, BAD)], A.ANOTHER_EXAMPLE, 4, 1),  # errori non confermati
    ([(1, HALF)], A.ANOTHER_EXAMPLE, 4, 1),
    ([(1, HINT)], A.HINTS_CLOSED, 5, 1),
    ([(1, (O.CORRECT, Au.GUIDED))], A.HINTS_CLOSED, 5, 1),
    ([(1, UNK)], A.ASK_HOW, 6, 0),
    ([(1, OK), (2, OK)], A.CHALLENGE, 7, 3),
    ([(1, OK), (2, OK), (5, OK)], A.CHALLENGE, 7, 7),
    ([(1, OK), (2, BAD), (3, OK)], A.ANOTHER_DAY, 8, 1),  # dopo un errore si riparte da un giorno
    # Sfida: una fallita lascia il livello; due riuscite autonome in giorni diversi lo consolidano.
    ([(1, OK), (2, OK), (5, BAD, 2)], A.BACK_TO_LEVEL, 7, 1),
    ([(1, OK), (2, OK), (5, HINT, 2)], A.BACK_TO_LEVEL, 7, 1),
    ([(1, OK), (2, OK), (5, UNK, 2)], A.ASK_HOW, 6, 0),
    ([(1, OK), (2, OK), (5, OK, 2)], A.CHALLENGE, 7, 1),
    ([(1, OK), (2, OK), (5, BAD, 2), (6, OK)], A.CHALLENGE, 7, 7),
    ([(1, OK), (2, OK), (5, OK, 2), (5, OK, 2)], A.CHALLENGE, 7, 1),
    ([(1, OK), (2, OK), (5, OK, 2), (6, OK, 2)], A.CHANGE_CONTEXT, 7, 3),
    ([(1, OK), (2, OK), (5, OK, 2), (6, OK, 2), (9, BAD, 2)], A.ANOTHER_EXAMPLE, 4, 1),
])
def test_rule_table(rows: list, action: A, rule: int, wait: int) -> None:
    last = rows[-1][0]
    d = run(trials(*rows), last)
    assert (d.action, d.rule, d.proposed_on) == (action, rule, day(last + wait))
    assert run(trials(*rows), 40).proposed_on == day(40)  # i giorni saltati non si accumulano


def test_failed_challenge_keeps_the_level_and_consolidated_level_is_kept_after_an_error() -> None:
    assert run(trials((1, OK), (2, OK), (5, BAD, 2)), 5).level == 1
    assert run(trials((1, OK), (2, OK), (5, OK, 2), (6, OK, 2), (9, BAD, 2)), 9).level == 2


def test_al08_rectifying_an_attempt_recomputes_the_decision() -> None:
    rows = trials((1, BAD, 1, E.INVERTED), (2, BAD, 1, E.INVERTED))
    assert run(rows, 2).action is A.CHANGE_EXPLANATION
    assert run([rows[0], replace(rows[1], error=None)], 2).action is A.ANOTHER_EXAMPLE
    assert run([rows[0], replace(rows[1], outcome=O.CORRECT, error=None)], 2).action is A.ANOTHER_DAY


def test_contradictory_declaration_is_to_clarify() -> None:
    t = replace(trials((1, UNK))[0], to_clarify=True)
    d = run([t], 1)
    assert (d.action, d.session_id, d.exercise_id) == (A.CLARIFY, "s0", "v1")


def test_al09_arrival_order_and_repeats_do_not_change_the_result() -> None:
    rng = random.Random(9)
    for _ in range(300):
        rows = trials(*[(rng.randint(1, 9), rng.choice([OK, TOOL, HINT, UNK, BAD, HALF, TODO]), rng.choice([1, 1, 2]),
                         rng.choice([None, E.INVERTED])) for _ in range(rng.randint(0, 8))])
        first = run(rows, 10)
        shuffled = [*rows, *rows]
        rng.shuffle(shuffled)
        assert run(shuffled, 10) == first


def test_initial_check_has_two_questions_and_can_be_skipped() -> None:
    q1 = run([], 1, check=Check(active=True))
    assert (q1.question, q1.exercise_id, q1.level) == (1, "v1", 1)
    one = trials((1, BAD))
    now = datetime(2026, 12, 14, tzinfo=UTC)
    q2 = run(one, 1, check=Check(active=True, answered=1), used={"v1": now})
    assert (q2.action, q2.question, q2.exercise_id, q2.level) == (A.INITIAL_CHECK, 2, "v2", 1)  # stessa difficoltà
    assert run(one, 1, check=Check(active=True, answered=2)).action is A.ANOTHER_EXAMPLE
    assert run(one, 1, check=Check(ended=True, answered=1)).action is A.ANOTHER_EXAMPLE
    assert run([], 1, check=Check(ended=True)).exercise_id == "guidato"


def test_exercise_is_the_one_seen_longest_ago() -> None:
    used = {e: datetime(2026, 12, n, tzinfo=UTC) for e, n in (("v1", 9), ("v2", 7), ("v3", 8), ("guidato", 10))}
    assert run(trials((1, HINT)), 1, used=used).exercise_id == "v2"
    assert run(trials((1, HINT)), 1, used={"v1": used["v1"]}).exercise_id == "v2"
