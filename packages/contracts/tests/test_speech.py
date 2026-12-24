import pytest
from pydantic import ValidationError

from passo_contracts.speech import SpeechPiece, SpeechRange, SpeechResult, base_media_type


def test_formati_ammessi_con_parametri():
    assert base_media_type("audio/webm;codecs=opus") == "audio/webm"
    assert base_media_type("AUDIO/MP4; codecs=mp4a.40.2") == "audio/mp4"
    assert base_media_type("audio/wav") == "audio/wav"
    assert base_media_type("audio/ogg") == "audio/ogg"
    for other in (None, "", "audio/mpeg", "video/webm", "text/plain"):
        assert base_media_type(other) is None


def test_json_con_from_e_to():
    raw = {"pieces": [{"start_ms": 0, "end_ms": 900, "text": "Ad Azio", "uncertain": [{"from": 3, "to": 7}]}],
           "language": "it", "model": "small", "mode": "LOCAL", "elapsed_ms": 5, "duration_ms": 1000}
    res = SpeechResult.model_validate(raw)
    assert res.pieces[0].uncertain[0].from_ == 3
    assert res.model_dump(mode="json") == raw
    assert SpeechRange(from_=0, to=1).model_dump() == {"from": 0, "to": 1}


def test_silenzio_e_un_esito_valido():
    assert SpeechResult(pieces=[], language="it", model="small", mode="REPLAY", elapsed_ms=0, duration_ms=20000)


@pytest.mark.parametrize("bad", [
    {"start_ms": 10, "end_ms": 5, "text": "a"},
    {"start_ms": 0, "end_ms": 5, "text": ""},
    {"start_ms": 0, "end_ms": 5, "text": "abc", "uncertain": [{"from": 2, "to": 9}]},
    {"start_ms": 0, "end_ms": 5, "text": "abc", "uncertain": [{"from": 2, "to": 2}]},
    {"start_ms": 0, "end_ms": 5, "text": "abc", "confidence": 0.4},
])
def test_pezzi_incoerenti_rifiutati_senza_ripetere_il_testo(bad):
    with pytest.raises(ValidationError) as exc:
        SpeechPiece.model_validate(bad)
    assert "abc" not in str(exc.value)
