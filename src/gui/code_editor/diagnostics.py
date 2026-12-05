"""Structured diagnostics shared by the editor, Problems panel and status bar."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Diagnostic:
    """One problem found in a document.

    Offsets are not stored: line and column are 1-based and stay valid for
    the Problems list even after the editor text changes.
    """

    line: int
    column: int
    message: str
    severity: str = "error"
    code: str = "syntax"
    end_line: int | None = None
    end_column: int | None = None
    context: str | None = None

    @property
    def location(self) -> str:
        return f"Line {self.line}, Col {self.column}"

    @property
    def label(self) -> str:
        return f"{self.location}: {self.message}"
