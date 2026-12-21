"""Prova di fumo dello staging (B22, criteri S1 e S5) dal tuo computer, solo con gli account sintetici.

    PASSO_STAGING_URL=https://passo-web-xxxx.onrender.com PASSO_DEMO_PASSWORD=... \
        uv run python scripts/staging_smoke.py [--hint] [--load 30]

Passa dallo stesso ingresso del browser (nginx su Render): Auth ospitata, core sulla rete privata, bucket privato.
Controlla: prontezza; login dei due profili con token ES256 (JWKS); isolamento tra famiglie su /v1/me e sulle
fonti (TI01, TI05); caricamento di un materiale del catalogo nel bucket, pagina da URL firmato, 404 dopo
l'eliminazione anche con l'URL ancora valido (TI05). Con --hint chiede un indizio vero (spende qualche
centesimo dal tetto). Con --load N fa N giri di letture in parallelo per gli errori intermittenti col pooler (S5).
Nessun contenuto nei messaggi d'uscita: solo esiti e codici.
"""

from __future__ import annotations

import argparse
import base64
import concurrent.futures as cf
import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
MAT = ROOT / "synthetic" / "materials"
DEMO = {"profilo-a": "profilo-a@passo.test", "profilo-b": "profilo-b@passo.test"}


class Smoke:
    def __init__(self, base: str, password: str) -> None:
        self.c = httpx.Client(base_url=base.rstrip("/"), timeout=30, follow_redirects=False)
        self.password = password
        self.failures: list[str] = []

    def check(self, label: str, ok: bool, detail: str = "") -> bool:
        print(f"{'OK ' if ok else 'NO '} {label}{' · ' + detail if detail and not ok else ''}")
        if not ok:
            self.failures.append(label)
        return ok

    def login(self, who: str) -> dict[str, str]:
        r = self.c.post("/auth/v1/token?grant_type=password", json={"email": DEMO[who], "password": self.password})
        if not self.check(f"login {who}", r.status_code == 200, f"HTTP {r.status_code}"):
            raise SystemExit(1)
        token = r.json()["access_token"]
        header = json.loads(base64.urlsafe_b64decode(token.split(".")[0] + "=="))
        self.check(f"token {who} asimmetrico (JWKS)", header.get("alg") in {"ES256", "RS256"}, header.get("alg", "?"))
        return {"Authorization": f"Bearer {token}"}

    def upload(self, h: dict, name: str) -> dict | None:
        data = (MAT / name).read_bytes()
        t = self.c.post("/v1/sources/uploads", headers={**h, "Idempotency-Key": str(uuid.uuid4())},
                        json={"mime": "application/pdf", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        if not self.check("prenotazione del caricamento", t.status_code in (200, 201), f"HTTP {t.status_code}"):
            return None
        ticket = t.json()
        if not ticket["uploadUrl"]:
            return ticket["source"]  # già caricato da un giro precedente non concluso
        put = self.c.put(ticket["uploadUrl"], content=data)
        self.check("byte nel bucket privato", put.status_code == 204, f"HTTP {put.status_code}")
        done = self.c.post(f"/v1/sources/{ticket['source']['id']}/complete", headers=h)
        self.check("controllo del file sul server", done.status_code == 200, f"HTTP {done.status_code}")
        return done.json() if done.status_code == 200 else None

    def run(self, *, hint: bool, load: int, owner: str = "profilo-a") -> int:
        r = self.c.get("/readyz")
        self.check("core pronto (database e coda)", r.status_code == 200, f"HTTP {r.status_code}")
        # «owner» carica, chiede l'indizio ed elimina; l'altro profilo controlla l'isolamento. Il controllo
        # giornaliero (B25) usa profilo-b, così non tocca le fonti di chi prova l'app con profilo-a.
        other = "profilo-b" if owner == "profilo-a" else "profilo-a"
        a, b = self.login(owner), self.login(other)
        me_a, me_b = (self.c.get("/v1/me", headers=h) for h in (a, b))
        self.check("/v1/me per entrambi", me_a.status_code == me_b.status_code == 200)
        self.check("famiglie diverse (TI01)", me_a.json().get("householdLabel") != me_b.json().get("householdLabel"))
        self.check("senza token: 401", self.c.get("/v1/me").status_code == 401)

        src = self.upload(a, "scheda-dinamica.pdf")
        if src:
            sid = src["id"]
            link = self.c.get(f"/v1/sources/{sid}/pages/1/url", headers=a)
            self.check("URL firmato della pagina", link.status_code == 200, f"HTTP {link.status_code}")
            url = link.json()["url"] if link.status_code == 200 else None
            if url:
                page = self.c.get(url)
                self.check("pagina dal bucket tramite il core", page.status_code == 200 and len(page.content) > 0,
                           f"HTTP {page.status_code}")
            self.check("l'altra famiglia non vede la fonte (TI05)",
                       self.c.get(f"/v1/sources/{sid}", headers=b).status_code == 404)
            if hint:
                self.hint(a, sid)
            gone = self.c.delete(f"/v1/sources/{sid}", headers=a)
            self.check("eliminazione della fonte", gone.status_code == 204, f"HTTP {gone.status_code}")
            if url:
                self.check("URL ancora valido ma fonte eliminata: 404", self.c.get(url).status_code == 404)
        if load:
            self.load(a, load)
        print(f"\n{'Tutto a posto' if not self.failures else f'{len(self.failures)} controlli non passati'}")
        return 1 if self.failures else 0

    def hint(self, h: dict, sid: str) -> None:
        me = self.c.get("/v1/me", headers=h).json()
        s = self.c.post("/v1/sessions", headers={**h, "Idempotency-Key": str(uuid.uuid4())},
                        json={"profileId": me["profiles"][0]["id"], "exerciseId": "fis-newton-01"})
        if not self.check("sessione di studio", s.status_code == 201, f"HTTP {s.status_code}"):
            return
        sess = s.json()["id"]
        self.c.put(f"/v1/sessions/{sess}/sources", headers=h, json={"sourceIds": [sid]})
        started = time.monotonic()
        r = self.c.post(f"/v1/sessions/{sess}/help", headers=h, json={"requestId": str(uuid.uuid4()), "stepId": "dati"})
        ms = int((time.monotonic() - started) * 1000)
        status = r.json().get("ai", {}).get("status") if r.status_code == 200 else f"HTTP {r.status_code}"
        self.check(f"indizio dal modello vero ({ms} ms)", status == "OK", str(status))

    def load(self, h: dict, rounds: int) -> None:
        paths = ["/v1/me", "/v1/agenda", "/v1/sources", "/v1/materials"]

        def one(i: int) -> int:
            return self.c.get(paths[i % len(paths)], headers=h).status_code

        started = time.monotonic()
        with cf.ThreadPoolExecutor(max_workers=8) as pool:
            codes = list(pool.map(one, range(rounds * len(paths))))
        bad = [c for c in codes if c != 200]
        self.check(f"carico leggero: {len(codes)} richieste in {time.monotonic() - started:.1f} s (S5)", not bad,
                   f"{len(bad)} errori: {sorted(set(bad))}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--hint", action="store_true", help="chiede un indizio al modello vero (spesa minima)")
    ap.add_argument("--load", type=int, default=0, metavar="N", help="N giri di letture in parallelo")
    ap.add_argument("--owner", choices=sorted(DEMO), default="profilo-a",
                    help="profilo che carica ed elimina la fonte di prova")
    args = ap.parse_args()
    base, password = os.environ.get("PASSO_STAGING_URL"), os.environ.get("PASSO_DEMO_PASSWORD")
    if not base or not password:
        print("servono PASSO_STAGING_URL e PASSO_DEMO_PASSWORD", file=sys.stderr)
        return 2
    return Smoke(base, password).run(hint=args.hint, load=args.load, owner=args.owner)


if __name__ == "__main__":
    sys.exit(main())
