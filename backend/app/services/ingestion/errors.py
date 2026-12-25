"""Ingestion failures."""


class IngestionError(Exception):
    """A permanent failure (corrupt file, no text, ...). Retrying will not help.

    ``str(error)`` is shown to the user, so it must be safe and actionable.
    """
