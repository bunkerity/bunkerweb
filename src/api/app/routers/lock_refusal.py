"""The HTTP answer for a write the database refused because it could not take a lock.

Every lock-taking writer in ``db_methods/`` answers a refused lock (deadlock, lock wait timeout, MariaDB 1020,
PostgreSQL ``55P03``, SQLite busy) with one retryable sentence instead of a driver error: the transaction was rolled
back and nothing was written, so the caller may send the same request again. That is a conflict (409), not a server
error (500) nor a malformed request (400). The routers recognise it by the sentences the database layer exports, never
by a substring of their own.
"""

from db_methods.common import LOCK_REFUSAL_MESSAGES  # type: ignore

LOCK_REFUSAL_STATUS = 409


def is_lock_refusal(message: object) -> bool:
    """Whether ``message`` is exactly one of the database layer's retryable lock refusals."""
    return isinstance(message, str) and message in LOCK_REFUSAL_MESSAGES
