"""Fase 7b · misura sul campo (blocco 9): numeri aggregati di una famiglia su un periodo, senza contenuti.

Legge solo conteggi, tempi, esiti e costi: mai testo dei messaggi, nomi dei file, titoli o note. Il resto della misura
(dati inventati notati, cosa ha aiutato) si annota a mano nel rapporto.

    PASSO_MIGRATION_DATABASE_URL=... uv run --no-project --with "psycopg[binary]" \
        python scripts/misura_campo.py fam-1 --days 14 > misura.md
"""

# ruff: noqa: S608 (query costruite solo da costanti di questo file; i valori passano come parametri)
from __future__ import annotations

import argparse
import os
import sys

import psycopg

H = "household_id = %(h)s"
MSG = f"FROM ingest.capture_message WHERE {H} AND created_at >= %(since)s"

QUERIES: list[tuple[str, str]] = [
    ("Acquisizioni avviate («Aggiungi»)", f"SELECT count(*) FROM ingest.capture WHERE {H} AND created_at >= %(since)s"),
    ("Acquisizioni confermate in agenda",
     f"SELECT count(*) FROM ingest.capture WHERE {H} AND applied_at >= %(since)s"),
    ("Minuti dall'avvio alla conferma (mediana)",
     "SELECT round((percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM applied_at - created_at)) "
     f"/ 60)::numeric, 1) FROM ingest.capture WHERE {H} AND applied_at >= %(since)s"),
    ("Messaggi inviati", f"SELECT count(*) {MSG}"),
    ("Messaggi con foto o PDF", f"SELECT count(*) {MSG} AND jsonb_array_length(attachments) > 0"),
    ("Messaggi di correzione (dopo il primo)", f"SELECT count(*) {MSG} AND seq > 1"),
    ("Messaggi non interpretati (FAILED o UNHANDLED)", f"SELECT count(*) {MSG} AND status IN ('FAILED', 'UNHANDLED')"),
    ("Attività inserite a mano",
     "SELECT count(*) FROM app.commitment c JOIN ingest.draft d ON d.id = c.draft_id "
     "WHERE c.household_id = %(h)s AND c.created_at >= %(since)s AND d.origin = 'MANUAL'"),
    ("Attività da «Aggiungi»",
     "SELECT count(*) FROM app.commitment c JOIN ingest.draft d ON d.id = c.draft_id "
     "WHERE c.household_id = %(h)s AND c.created_at >= %(since)s AND d.origin = 'CAPTURE'"),
    ("Sessioni di studio avviate", f"SELECT count(*) FROM app.study_session WHERE {H} AND started_at >= %(since)s"),
    ("Sessioni completate", f"SELECT count(*) FROM app.study_session WHERE {H} AND completed_at >= %(since)s"),
    ("Minuti di studio attivo",
     f"SELECT coalesce(round(sum(active_seconds) / 60.0), 0) FROM app.study_session WHERE {H} "
     "AND started_at >= %(since)s"),
    ("Indizi chiesti", f"SELECT count(*) FROM app.help_event WHERE {H} AND created_at >= %(since)s"),
    ("Indizi dal materiale (AI) riusciti",
     f"SELECT count(*) FROM app.help_event WHERE {H} AND created_at >= %(since)s AND origin = 'AI' AND outcome = 'OK'"),
    ("Documenti veri caricati",
     f"SELECT count(*) FROM ingest.source WHERE {H} AND created_at >= %(since)s AND catalog_id IS NULL "
     "AND status IN ('READY', 'DELETED')"),
    ("Documenti veri cancellati (a mano, scaduti o con lo spegnimento)",
     f"SELECT count(*) FROM ingest.source WHERE {H} AND deleted_at >= %(since)s AND catalog_id IS NULL"),
]

AI = ("SELECT operation, mode, count(*) AS calls, count(*) FILTER (WHERE outcome = 'OK') AS ok, "
      "round(coalesce(sum(cost_eur), 0), 4) AS eur, bool_and(cost_known) AS known, "
      "percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50, "
      "percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95 "
      "FROM lab.ai_usage WHERE household_id = %(h)s AND at >= %(since)s GROUP BY 1, 2 ORDER BY 1, 2")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("household", help="slug della famiglia, es. fam-1")
    ap.add_argument("--days", type=int, default=14)
    args = ap.parse_args(argv)
    dsn = os.environ.get("PASSO_MIGRATION_DATABASE_URL")
    if not dsn:
        print("serve PASSO_MIGRATION_DATABASE_URL", file=sys.stderr)
        return 2
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM app.household WHERE slug = %s", (args.household,))
        row = cur.fetchone()
        if row is None:
            print(f"famiglia sconosciuta: {args.household}", file=sys.stderr)
            return 2
        cur.execute("SELECT now() - make_interval(days => %s), now()", (args.days,))
        since, now = cur.fetchone()
        p = {"h": row[0], "since": since}
        print(f"# Misura sul campo · {args.household} · ultimi {args.days} giorni\n")
        print(f"Dal {since:%d/%m/%Y %H:%M} al {now:%d/%m/%Y %H:%M} (UTC). Solo numeri, nessun contenuto.\n")
        print("| Misura | Valore |\n|---|---:|")
        for label, sql in QUERIES:
            cur.execute(sql, p)
            value = cur.fetchone()[0]
            print(f"| {label} | {'—' if value is None else value} |")
        cur.execute(AI, p)
        rows = cur.fetchall()
        print("\n## Chiamate al modello\n")
        if not rows:
            print("Nessuna chiamata registrata nel periodo.")
        else:
            print("| Operazione | Modo | Chiamate | Riuscite | Spesa € | Costo noto | p50 ms | p95 ms |\n"
                  "|---|---|---:|---:|---:|---|---:|---:|")
            for op, mode, calls, ok, eur, known, p50, p95 in rows:
                print(f"| {op} | {mode} | {calls} | {ok} | {eur} | {'sì' if known else 'no'} | "
                      f"{'—' if p50 is None else int(p50)} | {'—' if p95 is None else int(p95)} |")
        cur.execute("SELECT to_regclass('ai.spend_month') IS NOT NULL")
        if cur.fetchone()[0]:
            cur.execute("SELECT month, spent_eur FROM ai.spend_month ORDER BY month DESC LIMIT 2")
            spend = cur.fetchall()
            if spend:
                print("\n## Spesa del servizio (tutte le famiglie)\n")
                for month, eur in spend:
                    print(f"- {month}: {eur} €")
    print("\n## Da annotare a mano\n\n- Dati inventati notati (attività, date o pagine che non c'erano)\n"
          "- Correzioni fatte dopo la conferma\n- Cosa ha aiutato e cosa no, secondo lo studente")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
