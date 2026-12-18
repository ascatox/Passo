"""Genera apps/web/src/api/errorCodes.ts dall'enum ErrorCode dei contratti (un solo enum, S1-05)."""

from __future__ import annotations

from pathlib import Path

from passo_contracts.errors import ErrorCode

OUT = Path(__file__).resolve().parent.parent / "apps" / "web" / "src" / "api" / "errorCodes.ts"


def render() -> str:
    codes = "\n".join(f'  "{c.value}",' for c in ErrorCode)
    return (
        "// File generato da scripts/gen_web_types.py: non modificare a mano (make contracts).\n"
        f"export const ERROR_CODES = [\n{codes}\n] as const;\n\n"
        "export type ErrorCode = (typeof ERROR_CODES)[number];\n"
    )


if __name__ == "__main__":
    OUT.write_text(render(), encoding="utf-8")
    print(f"scritto: {OUT}")
