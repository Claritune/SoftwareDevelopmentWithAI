"""Typed errors. The CLI turns them into a message and a non-zero exit code."""

from __future__ import annotations


class HealError(Exception):
    """Base class for expected, user-facing harness errors."""

    exit_code = 1


class ConfigError(HealError):
    pass


class NoRunError(HealError):
    """No run exists (or the named run does not)."""


class StepOrderError(HealError):
    """A step was requested before the steps it depends on are done."""


class ProcessError(HealError):
    """A subprocess failed in a way the caller did not expect."""


class ValidationFailed(HealError):
    """Agent output or human input failed validation; details are in `problems`."""

    def __init__(self, message: str, problems: list[str] | None = None) -> None:
        super().__init__(message)
        self.problems = problems or []


class NotImplementedYet(HealError):
    """Stub for a module that a later wave implements."""

    exit_code = 3
