"""Errors shared by catalog generation and room commands."""


class GenerationError(Exception):
    """An actionable catalog error with a stable machine-readable code."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


class RoomError(Exception):
    """A rejected room operation safe to translate to a client error."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)
