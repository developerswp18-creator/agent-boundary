"""Configuration resolution shared by the API and the admin CLI (ST-01)."""

from __future__ import annotations

import pytest
from agent_boundary import cli, runtime_config
from agent_boundary.config import Settings
from sqlalchemy.engine import make_url

HARD_PW = "p@ss:w/ord#1?x=y&z%41 +é"  # URL-reserved characters, a space and a non-ASCII letter
BASE = {"AB_DB_HOST": "postgres", "AB_DB_NAME": "ab", "AB_APP_DB_PASSWORD": HARD_PW}


def test_components_build_a_correctly_quoted_url_for_reserved_characters():
    url = runtime_config.app_database_url(BASE)
    parsed = make_url(url)
    assert parsed.password == HARD_PW  # decodes back to exactly the original
    assert (parsed.username, parsed.host, parsed.port, parsed.database) == (
        "ab_app", "postgres", 5432, "ab")
    assert "p@ss" not in url.split("@", 1)[0].split(":", 2)[2]  # '@' in the password is encoded


def test_explicit_url_is_used_as_given_when_not_privileged():
    u = "postgresql+asyncpg://ab_app:x@h:5432/ab"
    assert runtime_config.app_database_url({"AB_DATABASE_URL": u}) == u


@pytest.mark.parametrize("env", [
    {"AB_DATABASE_URL": "postgresql+asyncpg://ab_owner:secret@h/ab"},
    {"AB_DATABASE_URL": "postgresql+asyncpg://postgres:secret@h/ab"},
    {**BASE, "AB_DB_USER": "ab_owner"},
    {**BASE, "AB_DB_USER": "POSTGRES"},
])
def test_privileged_roles_are_refused_for_runtime_and_admin(env):
    with pytest.raises(runtime_config.ConfigError) as exc:
        runtime_config.app_database_url(env)
    assert "privileged" in str(exc.value) and "secret" not in str(exc.value)


def test_never_falls_back_to_the_owner_password():
    """Only the owner password is present: that must be an error, not a silent privileged login."""
    env = {"AB_DB_HOST": "postgres", "AB_DB_NAME": "ab", "POSTGRES_PASSWORD": "owner-secret-1"}
    with pytest.raises(runtime_config.ConfigError) as exc:
        runtime_config.app_database_url(env)
    assert "owner-secret-1" not in str(exc.value)
    assert "AB_APP_DB_PASSWORD" in exc.value.missing[0]


def test_missing_location_names_the_variables_not_the_values():
    with pytest.raises(runtime_config.ConfigError) as exc:
        runtime_config.app_database_url({"AB_APP_DB_PASSWORD": HARD_PW})
    assert exc.value.missing == ["AB_DB_HOST", "AB_DB_NAME"]
    assert HARD_PW not in str(exc.value)


def test_password_can_come_from_a_file(tmp_path):
    f = tmp_path / "pw"
    f.write_text(HARD_PW + "\n")
    env = {"AB_DB_HOST": "h", "AB_DB_NAME": "ab", "AB_APP_DB_PASSWORD_FILE": str(f)}
    assert make_url(runtime_config.app_database_url(env)).password == HARD_PW
    with pytest.raises(runtime_config.ConfigError) as exc:
        runtime_config.app_database_url({**env, "AB_APP_DB_PASSWORD_FILE": str(tmp_path / "no")})
    assert "cannot be read" in str(exc.value)


def test_owner_url_is_separate_and_explicit():
    env = {**BASE, "POSTGRES_PASSWORD": "owner:pw/1"}
    owner = make_url(runtime_config.owner_database_url(env))
    assert owner.username == "ab_owner" and owner.password == "owner:pw/1"
    with pytest.raises(runtime_config.ConfigError):
        runtime_config.owner_database_url(BASE)  # no owner password configured


def test_sanitize_removes_configured_secrets_and_url_passwords():
    env = {**BASE, "POSTGRES_PASSWORD": "owner-secret-1"}
    msg = (f"could not connect postgresql://ab_app:{HARD_PW}@h/ab and owner-secret-1 "
           "password=abc12345")
    out = runtime_config.sanitize(msg, env)
    assert HARD_PW not in out and "owner-secret-1" not in out and "abc12345" not in out


def test_settings_resolves_the_url_from_components_and_accepts_an_explicit_one(monkeypatch, tmp_path):
    for k, v in BASE.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("AB_SIGNING_KEY_FILE", str(tmp_path / "k"))
    assert make_url(Settings().database_url).password == HARD_PW
    explicit = Settings(database_url="postgresql+asyncpg://u:p@h/d", signing_key_file=tmp_path / "k")
    assert explicit.database_url == "postgresql+asyncpg://u:p@h/d"


def test_settings_error_is_sanitized(monkeypatch, tmp_path):
    for k in ("AB_DB_HOST", "AB_DB_NAME", "AB_APP_DB_PASSWORD", "AB_DATABASE_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("POSTGRES_PASSWORD", "owner-secret-9")
    with pytest.raises(ValueError) as exc:
        Settings(signing_key_file=tmp_path / "k")
    assert "owner-secret-9" not in str(exc.value)


def test_cli_reports_configuration_errors_without_secrets_and_exits_2(monkeypatch, capsys):
    for k in ("AB_DB_HOST", "AB_DB_NAME", "AB_APP_DB_PASSWORD", "AB_DATABASE_URL", "AB_DB_USER"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("POSTGRES_PASSWORD", "owner-secret-9")  # present, must not be used
    code = cli.main(["revoke-sessions", "dev-admin"])
    err = capsys.readouterr().err
    assert code == 2
    assert "configuration error" in err and "docker compose exec" in err
    assert "owner-secret-9" not in err and "AB_APP_DB_PASSWORD" in err


def test_cli_refuses_to_overwrite_a_credentials_file(tmp_path, monkeypatch, capsys):
    out = tmp_path / "creds.tsv"
    out.write_text("keep me")
    for k, v in BASE.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(cli, "_db", lambda: _FakeDb())
    assert cli.main(["rotate-dev-credentials", "--out", str(out)]) == 3
    assert out.read_text() == "keep me"
    assert "refusing to overwrite" in capsys.readouterr().err


class _FakeDb:
    """Reaches the file-exists check without a database: it only lists one dev operator."""

    def begin(self):
        class Ctx:
            async def __aenter__(self):
                return _FakeConn()

            async def __aexit__(self, *a):
                return False

        return Ctx()

    async def dispose(self):
        return None


class _FakeConn:
    async def execute(self, *a, **k):
        class R:
            def all(self):
                return [("dev-admin",)]

        return R()
