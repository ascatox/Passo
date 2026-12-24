"""CR-004 O7: si disegna solo un collegamento che le fonti sostengono."""

from __future__ import annotations

from passo_core.domain.oral_map import links


def el(label: str, *forms: str, kind: str = "NAME") -> dict:
    return {"id": label.lower(), "kind": kind, "label": label, "any_of": list(forms)}


def concept(cid: str, to: list[str], elements: list[dict], *quotes: str) -> dict:
    return {"id": cid, "links": to, "elements": elements, "quotes": list(quotes)}


ANTONIO, CESARE = el("Antonio", "Marco Antonio"), el("Cesare")


def test_a_shared_name_in_both_sentences_draws_one_link() -> None:
    a = concept("a", ["b"], [ANTONIO], "Antonio formò il triumvirato.")
    b = concept("b", ["a"], [ANTONIO], "A Filippi vinse Marco Antonio.")
    assert links([a, b]) == [{"fromId": "a", "toId": "b", "names": ["Antonio"]}]


def test_without_support_nothing_is_drawn() -> None:
    year = el("43 a.C.", kind="DATE")
    a = concept("a", ["b"], [ANTONIO, year], "Antonio agì nel 43 a.C.")
    for b in (concept("b", [], [CESARE], "Cesare morì nel 43 a.C."),  # nessun nome in comune: la data non basta
              concept("b", [], [ANTONIO], "La vittoria cambiò tutto."),  # il nome non è nella sua frase
              concept("b", [], [ANTONIO]),  # frase non conservata
              concept("c", [], [ANTONIO], "Antonio perse.")):  # nessun link dichiarato
        assert links([a, b]) == []
