from __future__ import annotations

from pathlib import Path

from rox.server.account import AccountService
from rox.server.migrations import run_migrations
from rox.server.store import AccountStore


def make_service(tmp_path: Path) -> AccountService:
    db_path = tmp_path / "server.db"
    run_migrations(db_path)
    return AccountService(AccountStore(db_path))


def verification_token(service: AccountService, email: str) -> str:
    with service.store.connect() as db:
        token = db.execute("SELECT email_verification_token FROM users WHERE email=?", (email,)).fetchone()[0]
    assert token
    return token


def verify_registered(service: AccountService, email: str) -> None:
    assert service.verify_email(verification_token(service, email))


def test_fresh_database_migrates_and_registers(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    token = service.register("test@example.com", "correct-horse-battery-staple")
    assert service.user_for_token(token) is None
    verify_registered(service, "test@example.com")
    user_id = service.user_for_token(service.login("test@example.com", "correct-horse-battery-staple"))
    assert user_id
    assert service.is_email_verified(user_id)


def test_unverified_users_cannot_login(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    service.register("verify@example.com", "correct-horse-battery-staple")
    try:
        service.login("verify@example.com", "correct-horse-battery-staple")
    except PermissionError as exc:
        assert "verified" in str(exc)
    else:
        raise AssertionError("unverified login unexpectedly succeeded")


def test_verification_can_be_resent_without_account_enumeration(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    service.register("resend@example.com", "correct-horse-battery-staple")
    with service.store.connect() as db:
        first = db.execute("SELECT email_verification_token FROM users WHERE email=?", ("resend@example.com",)).fetchone()[0]
    service.email.send_verification = lambda *_args: True
    assert service.resend_verification("resend@example.com") is True
    with service.store.connect() as db:
        second = db.execute("SELECT email_verification_token FROM users WHERE email=?", ("resend@example.com",)).fetchone()[0]
    assert second and second != first
    assert service.resend_verification("missing@example.com") is False


def test_password_reset_invalidates_sessions(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    service.register("reset@example.com", "correct-horse-battery-staple")
    verify_registered(service, "reset@example.com")
    session = service.login("reset@example.com", "correct-horse-battery-staple")
    reset_token = service.request_password_reset("reset@example.com")

    assert reset_token
    assert service.reset_password(reset_token, "new-correct-password")
    assert service.user_for_token(session) is None
    assert service.login("reset@example.com", "new-correct-password")


def test_reset_token_is_single_use(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    service.register("single@example.com", "correct-horse-battery-staple")
    reset_token = service.request_password_reset("single@example.com")

    assert reset_token
    assert service.reset_password(reset_token, "new-correct-password")
    assert not service.reset_password(reset_token, "another-password")
