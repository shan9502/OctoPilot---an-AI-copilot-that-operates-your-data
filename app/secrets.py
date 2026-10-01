"""Credential boundary for target database passwords.

SQLite stores connection identity and metadata only.  Passwords are delegated
to the operating-system credential backend via ``keyring`` and are injected
into a connector only for the short-lived connect call.
"""

from __future__ import annotations

import keyring
from keyring.errors import KeyringError

from app.exceptions import ConnectionError


class CredentialStore:
    """Small wrapper that prevents ordinary metadata code from seeing secrets."""

    SERVICE_NAME = "crud-automation-agent"

    def put_database_password(self, connection_id: str, password: str) -> None:
        try:
            keyring.set_password(self.SERVICE_NAME, connection_id, password)
        except KeyringError as exc:
            raise ConnectionError("Could not store database credentials securely") from exc

    def get_database_password(self, connection_id: str) -> str:
        try:
            password = keyring.get_password(self.SERVICE_NAME, connection_id)
        except KeyringError as exc:
            raise ConnectionError("Could not retrieve database credentials securely") from exc
        if password is None:
            raise ConnectionError("Database credentials are unavailable; configure the connection again")
        return password

    def delete_database_password(self, connection_id: str) -> None:
        try:
            keyring.delete_password(self.SERVICE_NAME, connection_id)
        except keyring.errors.PasswordDeleteError:
            # A missing credential is already the desired end state.
            return
        except KeyringError as exc:
            raise ConnectionError("Could not remove database credentials securely") from exc
