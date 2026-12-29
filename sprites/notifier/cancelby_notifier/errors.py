"""Typed notifier errors: unconnected live connectors, locked recipients and rejected projections."""


class NotConnectedError(RuntimeError):
    """A live Sprites connector is not configured or not attached; nothing was sent."""


class RecipientNotAllowedError(ValueError):
    """A message was addressed to anyone other than the configured owner demo mailbox."""


class ProjectionRejectedError(ValueError):
    """A reminder projection failed validation or freshness checks; the run fails closed."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class RunSupersededError(RuntimeError):
    """This worker's run lease expired and another attempt took the run over; stop delivering."""
