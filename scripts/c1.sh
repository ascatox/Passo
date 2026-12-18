#!/usr/bin/env bash
# C1 · avvio riproducibile da zero, con tempi e versioni. Distrugge il volume locale del database.
set -euo pipefail
cd "$(dirname "$0")/.."
log="var/c1-$(date +%Y%m%d-%H%M%S).log"
mkdir -p var
exec > >(tee "$log") 2>&1
echo "# C1 · $(date -Iseconds)"
echo "commit: $(git rev-parse --short HEAD 2>/dev/null || echo n/d)"
docker --version; docker compose version; make --version | head -1
uname -sm
t() { local s=$(date +%s); "$@"; echo ">> $* : $(( $(date +%s) - s )) s"; }
T0=$(date +%s)
t docker compose down -v
t make up
t make migrate
t make seed
echo "--- secondo seed (atteso: solo righe invariate) ---"
t make seed
for i in $(seq 1 30); do curl -fsS localhost:8000/readyz && break; sleep 1; done; echo
echo ">> totale: $(( $(date +%s) - T0 )) s"
echo "registro: $log"
