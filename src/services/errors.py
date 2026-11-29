"""Define shared persistence failures."""


class DataWriteError(Exception):
    """Report a change that could not be stored atomically."""

    pass


class DataReadError(Exception):
    """Report stored data that could not be read or interpreted."""

    pass
