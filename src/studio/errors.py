"""Shared exception hierarchy. Every module raises these; the GUI catches StudioError."""


class StudioError(Exception):
    """Base class for all application errors."""


class ValidationError(StudioError):
    """An input value failed validation (bad units, out of range, impossible geometry...)."""


class CoordinateError(ValidationError):
    """A coordinate or motion computation received invalid input."""


class GCodeError(StudioError):
    """G-code could not be processed."""


class ProfileError(StudioError):
    """A printer profile is invalid or could not be stored/loaded."""
