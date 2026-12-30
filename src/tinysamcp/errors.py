"""Errors raised while talking to a tinySA."""


class TinySAError(Exception):
    """A recoverable device or connection error."""


class NotConnectedError(TinySAError):
    """Raised when a command needs an open connection."""


class DeviceTimeoutError(TinySAError):
    """Raised when the analyzer does not answer in time."""


class IdentifyError(TinySAError):
    """Raised when the serial device is not a tinySA."""


class WriteDisabledError(TinySAError):
    """Raised when a write tool is used before the user enables its permission."""
