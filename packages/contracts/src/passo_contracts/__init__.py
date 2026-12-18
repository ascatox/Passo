"""Contratti condivisi di Passo: modelli Pydantic, codici d'errore, snapshot degli schemi."""

from .errors import RETRY_POLICY, ErrorCode, Problem
from .extraction import SCHEMA_VERSION, ExtractionResult, validate_extraction

__all__ = ["ErrorCode", "Problem", "RETRY_POLICY", "SCHEMA_VERSION", "ExtractionResult", "validate_extraction"]
