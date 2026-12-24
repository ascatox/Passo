"""Regole pure di «Ripeti con Passo» (CR-004 O1)."""

from __future__ import annotations

from passo_core.domain import oral as r


def seg(state: str = r.DONE, text: str | None = "Augusto", unresolved: bool = False, audio: bool = True) -> r.Segment:
    return r.Segment(state, text, unresolved, audio)


def test_stale_job_reads_as_failed() -> None:
    assert r.effective_state(r.RUNNING, 899, 900) == r.RUNNING
    assert r.effective_state(r.RUNNING, 900, 900) == r.FAILED
    assert r.effective_state(r.DONE, 9999, 900) == r.DONE


def test_only_a_confirmed_turn_reopens_on_change() -> None:
    assert [r.turn_after_change(s) for s in (r.OPEN, r.CLOSED, r.CONFIRMED)] == [r.OPEN, r.CLOSED, r.CLOSED]


def test_confirm_rules() -> None:
    assert r.confirm_problem(r.OPEN, [seg()], 1)
    assert r.confirm_problem(r.CLOSED, [seg()], 1) is None
    assert r.confirm_problem(r.CLOSED, [seg(), seg(r.RUNNING, None)], 2)
    assert r.confirm_problem(r.CLOSED, [seg(), seg(r.FAILED, None)], 2)
    assert r.confirm_problem(r.CLOSED, [seg(), seg(r.FAILED, None, unresolved=True)], 2) is None
    assert r.confirm_problem(r.CLOSED, [seg()], 2)  # un segmento non è mai arrivato
    assert r.confirm_problem(r.CLOSED, [seg(r.MANUAL, "scritto", audio=False)], 2) is None
    assert r.confirm_problem(r.CLOSED, [seg(r.FAILED, None), seg(r.MANUAL, "scritto", audio=False)], 1) is None
    assert r.confirm_problem(r.CLOSED, [seg(text="  ")], 1)
    assert r.confirm_problem(r.CLOSED, [], 0)
    assert r.confirm_problem(r.CLOSED, [seg(unresolved=True)], 1)


def test_join_moves_the_uncertain_spans() -> None:
    j = r.join([(0, 900, " Nel 27", [(5, 7)]), (900, 1500, "  ", []), (21000, 22000, "Augusto", [(0, 7)])])
    assert j.text == "Nel 27 Augusto"
    assert [j.text[s["from"]:s["to"]] for s in j.uncertain] == ["27", "Augusto"]
    assert [j.text[p["from"]:p["to"]] for p in j.pieces] == ["Nel 27", "Augusto"]
    assert j.pieces[1]["startMs"] == 21000


def test_edit() -> None:
    assert r.edit(r.DONE, "a", False, "a", False) is None
    assert r.edit(r.FAILED, None, False, "", False) is None
    assert r.edit(r.FAILED, None, False, "scrivo", False) == r.Edit("scrivo", r.MANUAL, False, True)
    assert r.edit(r.FAILED, None, False, "", True) == r.Edit(None, r.FAILED, True, False)
    assert r.edit(r.DONE, "a", False, "b", False) == r.Edit("b", r.DONE, False, True)
