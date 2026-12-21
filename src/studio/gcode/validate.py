"""Validation = the shared interpreter's diagnostics, summarised. No second parser or interpreter."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .interpreter import Diagnostic, InterpretationResult, InterpreterConfig, Severity, interpret
from .model import GCodeDocument


@dataclass
class ValidationReport:
    result: InterpretationResult

    @property
    def diagnostics(self) -> list[Diagnostic]:
        return self.result.diagnostics

    def of(self, sev: Severity) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity is sev]

    @property
    def ok(self) -> bool:
        return not self.of(Severity.ERROR)


def validate(doc: GCodeDocument, config: Optional[InterpreterConfig] = None) -> ValidationReport:
    return ValidationReport(interpret(doc, config))
