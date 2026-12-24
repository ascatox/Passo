"""Misura la trascrizione locale su tracce sintetiche (CR-004 O1) e scrive docs/valutazione/voce-O1.md.

Solo voci sintetiche (pico2wave, oppure espeak-ng) dal testo synthetic/oral/ripetizione-lunga.txt. Le tracce
passano dal servizio passo-stt, avviato qui su una porta libera (oppure --url per uno già acceso).

    PASSO_STT_MODEL=/cartella/modello make voce-misura STT_PY=/percorso/python
"""

from __future__ import annotations

import argparse
import io
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from datetime import date
from importlib import metadata
from pathlib import Path

from passo_contracts.speech import SERVICE_TOKEN_HEADER, TRANSCRIBE_PATH

ROOT = Path(__file__).resolve().parents[1]
TEXT = ROOT / "synthetic" / "oral" / "ripetizione-lunga.txt"
REPORT = ROOT / "docs" / "valutazione" / "voce-O1.md"
TOKEN = os.environ.get("PASSO_SERVICE_TOKEN", "dev-only-service-token-0123456789")
TERMS = ["Azio", "Filippi", "Ottaviano", "Antonio", "Lepido", "Cleopatra", "Bruto", "Cassio", "triumvirato"]
MINUTES = (1, 3, 5)
SENTENCE_PAUSE_S = 0.5
SILENCE_S = 20
SILENCE_PHRASES = ("Ottaviano vinse la battaglia di Azio.",
                   "Dopo la vittoria l'Egitto diventò una provincia romana.")


def synth(sentence: str, folder: Path, engine: str) -> tuple[wave._wave_params, bytes]:
    out = folder / "frase.wav"
    cmd = ["pico2wave", "-l", "it-IT", "-w", str(out), sentence] if engine == "pico2wave" else \
          ["espeak-ng", "-v", "it", "-w", str(out), sentence]
    subprocess.run(cmd, check=True, capture_output=True)  # noqa: S603
    with wave.open(str(out), "rb") as w:
        return w.getparams(), w.readframes(w.getnframes())


def silence(params, seconds: float) -> bytes:
    return b"\0" * (int(params.framerate * seconds) * params.sampwidth * params.nchannels)


def wav_bytes(params, frames: bytes) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(params.nchannels)
        w.setsampwidth(params.sampwidth)
        w.setframerate(params.framerate)
        w.writeframes(frames)
    return out.getvalue()


def track(sentences: list[str], target_s: float, folder: Path, engine: str) -> tuple[bytes, str, float]:
    """Frasi intere, con una breve pausa, fino a raggiungere la durata voluta."""
    frames, used, params = bytearray(), [], None
    for sentence in sentences:
        params, audio = synth(sentence, folder, engine)
        frames += audio + silence(params, SENTENCE_PAUSE_S)
        used.append(sentence)
        if len(frames) / (params.framerate * params.sampwidth) >= target_s:
            break
    return wav_bytes(params, bytes(frames)), " ".join(used), len(frames) / (params.framerate * params.sampwidth)


def convert(data: bytes, folder: Path, name: str, *codec: str) -> bytes:
    src, dst = folder / "in.wav", folder / name
    src.write_bytes(data)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), *codec, str(dst)], check=True)  # noqa: S603, S607
    return dst.read_bytes()


def words(text: str) -> list[str]:
    text = text.lower().replace("a.c.", " avanti cristo ")
    text = re.sub(r"(\d)\s*ac\b", r"\1 avanti cristo", text)
    return re.findall(r"[a-zà-ù0-9]+", text)


def distance(ref: list[str], hyp: list[str]) -> int:
    row = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, row[0] = row[0], i
        for j, h in enumerate(hyp, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (r != h))
    return row[-1]


def compare(reference: str, result: dict) -> dict:
    heard = " ".join(p["text"] for p in result["pieces"])
    ref, hyp = words(reference), words(heard)
    terms = {t: (ref.count(t.lower()), min(ref.count(t.lower()), hyp.count(t.lower()))) for t in TERMS}
    years = [w for w in ref if re.fullmatch(r"\d{2}", w) and w not in {"15"}]
    dates = (len(years), sum(min(years.count(y), hyp.count(y)) for y in set(years)))
    return {"wer": distance(ref, hyp) / max(1, len(ref)), "ref_words": len(ref), "terms": terms, "dates": dates,
            "uncertain": sum(len(p["uncertain"]) for p in result["pieces"])}


def post(url: str, data: bytes, content_type: str) -> tuple[dict, float]:
    req = urllib.request.Request(url + TRANSCRIBE_PATH, data=data,  # noqa: S310 indirizzo locale
                                 headers={"Content-Type": content_type, SERVICE_TOKEN_HEADER: TOKEN})
    started = time.monotonic()
    with urllib.request.urlopen(req, timeout=900) as res:  # noqa: S310
        return json.load(res), time.monotonic() - started


def health(url: str) -> dict | None:
    try:
        with urllib.request.urlopen(url + "/healthz", timeout=2) as res:  # noqa: S310
            return json.load(res)
    except (urllib.error.URLError, OSError):
        return None


def start_service(model: str) -> tuple[subprocess.Popen, str]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, PASSO_SERVICE_TOKEN=TOKEN, PASSO_STT_MODE="LOCAL", PASSO_STT_MODEL=model,
               PASSO_STT_HOST="127.0.0.1", PASSO_STT_PORT=str(port))
    proc = subprocess.Popen([sys.executable, "-m", "passo_stt"], env=env,  # noqa: S603
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return proc, f"http://127.0.0.1:{port}"


def peak_rss_mb(pid: int) -> int | None:
    try:
        status = Path(f"/proc/{pid}/status").read_text()
        return int(re.search(r"VmHWM:\s+(\d+)", status).group(1)) // 1024
    except (OSError, AttributeError):
        return None


def hardware() -> str:
    cpu, ram = platform.processor() or platform.machine(), ""
    try:
        cpu = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text()).group(1)
        kb = int(re.search(r"MemTotal:\s+(\d+)", Path("/proc/meminfo").read_text()).group(1))
        ram = f", {kb / 1024 / 1024:.0f} GB di RAM"
    except (OSError, AttributeError):
        pass
    return f"{cpu}, {os.cpu_count()} core{ram}, {platform.system()} {platform.machine()}, senza GPU"


def version(package: str) -> str:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return "?"


def it(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--url", help="servizio già acceso; altrimenti ne avvia uno")
    args.add_argument("--model", default=os.environ.get("PASSO_STT_MODEL", "small"))
    args.add_argument("--model-note", default="", help="descrizione del modello per il rapporto")
    args.add_argument("--report", type=Path, default=REPORT)
    opts = args.parse_args()
    engine = next((e for e in ("pico2wave", "espeak-ng") if shutil.which(e)), None)
    if engine is None or not shutil.which("ffmpeg"):
        print("Servono pico2wave (o espeak-ng) e ffmpeg.", file=sys.stderr)
        return 2
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", TEXT.read_text(encoding="utf-8").strip()) if s]

    proc, url = (None, opts.url) if opts.url else start_service(opts.model)
    try:
        started = time.monotonic()
        while not (state := health(url)) or not state["ready"]:
            if time.monotonic() - started > 900 or (proc and proc.poll() is not None):
                print("Motore non pronto: serve l'extra «whisper» e un modello.", file=sys.stderr)
                return 2
            time.sleep(0.5)
        load_s = time.monotonic() - started
        assert state["mode"] == "LOCAL", "la misura ha senso solo con il motore vero"  # noqa: S101

        rows, formats, loads = [], [], {}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            tracks = {m: track(sentences, m * 60, folder, engine) for m in MINUTES}
            for minutes, (data, reference, seconds) in tracks.items():
                loads[minutes] = os.getloadavg()[0]
                result, wall = post(url, data, "audio/wav")
                rows.append((minutes, seconds, result, wall, compare(reference, result)))
                print(f"{minutes} min: {wall:.1f} s", flush=True)

            params, first = synth(SILENCE_PHRASES[0], folder, engine)
            _, second = synth(SILENCE_PHRASES[1], folder, engine)
            gap = wav_bytes(params, first + silence(params, SILENCE_S) + second)
            gap_start = len(first) / (params.framerate * params.sampwidth)
            data, reference, _ = tracks[MINUTES[0]]
            for label, content_type, payload, ref in (
                ("silenzio di 20 s, wav", "audio/wav", gap, " ".join(SILENCE_PHRASES)),
                ("silenzio di 20 s, webm/opus", "audio/webm;codecs=opus",
                 convert(gap, folder, "s.webm", "-c:a", "libopus", "-b:a", "32k"), " ".join(SILENCE_PHRASES)),
                ("silenzio di 20 s, mp4/aac", "audio/mp4",
                 convert(gap, folder, "s.mp4", "-c:a", "aac", "-b:a", "64k"), " ".join(SILENCE_PHRASES)),
                ("traccia da 1 minuto, webm/opus", "audio/webm;codecs=opus",
                 convert(data, folder, "a.webm", "-c:a", "libopus", "-b:a", "32k"), reference),
                ("traccia da 1 minuto, mp4/aac", "audio/mp4",
                 convert(data, folder, "a.mp4", "-c:a", "aac", "-b:a", "64k"), reference),
                ("traccia da 1 minuto, ogg/opus", "audio/ogg;codecs=opus",
                 convert(data, folder, "a.ogg", "-c:a", "libopus", "-b:a", "32k"), reference),
            ):
                result, wall = post(url, payload, content_type)
                formats.append((label, len(payload), result, wall, compare(ref, result)))
                print(f"{label}: {wall:.1f} s", flush=True)
        rss = peak_rss_mb(proc.pid) if proc else None
    finally:
        if proc:
            proc.terminate()
            proc.wait(10)

    lines = [
        "# Trascrizione locale · misura O1",
        "",
        f"Generato da `make voce-misura` (`scripts/misura_voce.py`) il {date.today().isoformat()}. **Solo voce "
        f"sintetica** ({engine}, italiano): non dice come va con la voce di un ragazzo, con rumore, con un microfono "
        "di iPad o con l'accento. Una sola esecuzione per traccia.",
        "",
        "## Ambiente",
        "",
        f"- Hardware: {hardware()}.",
        f"- Modello: {opts.model_note or state['model']}, int8, faster-whisper {version('faster-whisper')}, "
        f"ctranslate2 {version('ctranslate2')}, av {version('av')}, thread "
        f"{os.environ.get('PASSO_STT_THREADS') or 'predefiniti'}.",
        "- Opzioni: `language=it`, `condition_on_previous_text=False`, `vad_filter=True`, `word_timestamps=True`, "
        "nessun `initial_prompt`.",
    ]
    if proc:
        lines.append(f"- Modello pronto dopo {it(load_s)} s dall'avvio del servizio (già sul disco)."
                     + (f" Picco di memoria del processo: {rss} MB." if rss else ""))
    lines += [
        "",
        "## Durata e tempi",
        "",
        "Fattore tempo reale = tempo di trascrizione / durata dell'audio (sotto 1 è più veloce del parlato).",
        "",
        "| Traccia | Durata audio | Trascrizione | Fattore tempo reale | Errore sulle parole | Intervalli incerti |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for minutes, seconds, _result, wall, c in rows:
        lines.append(f"| {minutes} min (wav) | {it(seconds)} s | {it(wall)} s | {it(wall / seconds, 2)} | "
                     f"{it(100 * c['wer'])}% ({c['ref_words']} parole) | {c['uncertain']} |")
    lines += ["", "Carico del computer prima di ogni traccia (media a 1 minuto, di tutti i processi): "
              + ", ".join(f"{m} min {it(v)}" for m, v in loads.items()) + f". Con {os.cpu_count()} core un carico alto "
              "di altri programmi allunga molto i tempi."]
    lines += ["", "## Termini chiave e date", "",
              "Occorrenze riconosciute con la grafia esatta / occorrenze lette. Una grafia diversa conta come errore.",
              "", "| Termine | " + " | ".join(f"{m} min" for m, *_ in rows) + " |",
              "|---|" + "---:|" * len(rows)]
    for term in TERMS:
        lines.append(f"| {term} | " + " | ".join(f"{c['terms'][term][1]}/{c['terms'][term][0]}" for *_, c in rows)
                     + " |")
    lines.append("| Anni (a.C.) | " + " | ".join(f"{c['dates'][1]}/{c['dates'][0]}" for *_, c in rows) + " |")
    lines += ["", "## Silenzio e formati", "",
              f"«Silenzio» = due frasi separate da {SILENCE_S} secondi di silenzio nello stesso segmento. La prima "
              f"frase dura circa {it(gap_start)} s.", "",
              "| Prova | Byte | Trascrizione | Durata letta | Pezzi (inizio-fine, s) | Errore sulle parole |",
              "|---|---:|---:|---:|---|---:|"]
    for label, size, result, wall, c in formats:
        spans = ", ".join(f"{it(p['start_ms'] / 1000)}-{it(p['end_ms'] / 1000)}" for p in result["pieces"])
        if len(result["pieces"]) > 4:
            spans = f"{len(result['pieces'])} pezzi"
        lines.append(f"| {label} | {size} | {it(wall)} s | {it(result['duration_ms'] / 1000)} s | {spans} | "
                     f"{it(100 * c['wer'])}% |")
    lines += ["", "## Che cosa è uscito dalle prove con il silenzio", "",
              "Testo dettato: «" + " ".join(SILENCE_PHRASES) + "»", ""]
    lines += [f"- {label}: «{' '.join(p['text'] for p in r['pieces'])}»" for label, _, r, _, _ in formats[:3]]
    opts.report.parent.mkdir(parents=True, exist_ok=True)
    opts.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"rapporto scritto: {opts.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
