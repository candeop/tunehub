"""A minimal in-memory imitation of the Zenodo API for development and tests."""

from fakenodo.store import (
    DepositionNotFound,
    FakenodoError,
    FakenodoStore,
    InvalidDepositionState,
)

__all__ = [
    "DepositionNotFound",
    "FakenodoError",
    "FakenodoStore",
    "InvalidDepositionState",
]
