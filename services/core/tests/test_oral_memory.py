"""CR-004 O8: intervalli, comparabilità e frasi di progresso. Nessun voto e nessun numero."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, timedelta

from passo_core.domain.oral_memory import Attempt, comparable, progress, propose, skill_for

D = date(2026, 12, 14)
DAY = timedelta(days=1)


def attempt(day: date = D, latest: str = "EXPOSED", autonomy: str | None = "ALONE", **extra) -> Attempt:
    values = {"concept_id": "c", "title": "La battaglia di Filippi", "source_sha": "s", "day": day, "first": latest,
              "after": None, "autonomy": autonomy, "asks": frozenset({"a", "b"}), "tools": frozenset(),
              "contested": False, "has_excerpt": True, "rule_version": "r"}
    return Attempt(**values | extra)


def test_review_from_the_next_day_then_three_and_seven() -> None:
    hinted = attempt(autonomy="WITH_HINT")
    assert propose([hinted], None, D).due == D + DAY
    one = [hinted, attempt(D + DAY)]
    assert propose(one, None, D + DAY).due == D + 4 * DAY
    two = [*one, attempt(D + 4 * DAY)]
    assert propose(two, None, D + 4 * DAY).due == D + 11 * DAY
    assert propose([*two, attempt(D + 11 * DAY)], None, D) is None
    assert propose([attempt()], None, D) is None  # mai stato un punto da rivedere


def test_never_past_the_day_before_the_exam() -> None:
    history = [attempt(autonomy="GUIDED"), attempt(D + DAY)]
    assert propose(history, D + 3 * DAY, D + DAY).due == D + 2 * DAY
    assert propose(history, D + DAY, D + DAY).due == D + 2 * DAY  # mai lo stesso giorno della prova


def test_contested_or_without_excerpt_never_promote() -> None:
    assert propose([attempt(latest="PARTIAL", contested=True)], None, D) is None
    missing = attempt(latest="NOT_MENTIONED", autonomy=None, has_excerpt=False)
    assert propose([missing], None, D).why == "Non ne avevi ancora parlato."
    silent = attempt(D + DAY, has_excerpt=False)
    assert propose([missing, silent], None, D + DAY).due == D + 2 * DAY  # senza frase l'intervallo non si allunga
    assert progress([attempt(autonomy="WITH_HINT")], silent) is None


def test_progress_only_when_comparable_and_documented() -> None:
    before = attempt(autonomy="WITH_HINT")
    now = attempt(D + DAY)
    said = "Ieri ti è servito un indizio. Oggi hai ricostruito la battaglia di Filippi da solo."
    assert progress([before], now) == said
    assert progress([before], attempt(D + 3 * DAY)).startswith("L'altra volta")
    assert not re.search(r"\d|%|voto", said)
    for other in (replace(now, source_sha="x"), replace(now, rule_version="x"), replace(now, asks=frozenset({"a"})),
                  replace(now, tools=frozenset({"MAPPA"})), replace(now, contested=True), replace(now, day=D),
                  replace(now, autonomy="WITH_HINT"), replace(now, first="PARTIAL")):
        assert progress([before], other) is None, other
    assert progress([replace(before, contested=True)], now) is None
    assert progress([attempt()], now) is None  # era già da solo: nessun progresso da dire
    assert comparable(before, replace(now, asks=frozenset({"a", "b", "c"})))
    assert "per intero" in progress([attempt(latest="PARTIAL")], now)


def test_no_skill_is_invented() -> None:
    assert skill_for("aug-filippi") is None


def test_aperto_senza_dire_se_e_servito_non_diventa_un_aiuto_usato() -> None:
    p = propose([attempt(autonomy="UNKNOWN")], None, date(2026, 12, 26))
    assert p is not None and p.why == "Avevi aperto un indizio: riprovalo senza."
