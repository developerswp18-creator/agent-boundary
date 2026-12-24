"""Real Docker Compose test of the documented credential-rotation workflow (ST-01).

Runs in an isolated, disposable Compose project (unique name, random port, generated secrets,
its own volumes). It never touches another project's containers or volumes: teardown runs
`down -v` for this project name only. SKIPPED when Docker is unavailable.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import socket
import stat
import subprocess
import time
import uuid
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.compose

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = ROOT / "infra" / "compose.yaml"


def _docker_ok() -> bool:
    if not shutil.which("docker"):
        return False
    try:
        return subprocess.run(["docker", "compose", "version"], capture_output=True,
                              timeout=30).returncode == 0 and subprocess.run(
            ["docker", "info"], capture_output=True, timeout=30).returncode == 0
    except Exception:
        return False


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Project:
    def __init__(self, tmp: Path) -> None:
        self.name = f"ab-it-{uuid.uuid4().hex[:8]}"
        self.port = _free_port()
        # Reserved characters on purpose: the password must survive URL building.
        self.app_pw = "p@ss/w:rd#1?" + secrets.token_hex(6)
        self.secrets = [self.app_pw]
        self.env = tmp / "env"
        lines = {"POSTGRES_PASSWORD": secrets.token_hex(12), "AB_APP_DB_PASSWORD": self.app_pw,
                 "AB_UPSTREAM_DB_PASSWORD": secrets.token_hex(12),
                 "AB_METRICS_TOKEN": secrets.token_hex(12), "AB_API_PORT": str(self.port)}
        self.secrets += [v for k, v in lines.items() if k != "AB_API_PORT"]
        fd = os.open(self.env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.writelines(f"{k}={v}\n" for k, v in lines.items())

    def compose(self, *args: str, check: bool = True, timeout: int = 900
                ) -> subprocess.CompletedProcess[str]:
        cmd = ["docker", "compose", "-p", self.name, "--env-file", str(self.env),
               "-f", str(COMPOSE_FILE), *args]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if check and r.returncode != 0:
            raise AssertionError(f"{' '.join(args)} failed ({r.returncode}): {self.scrub(r.stderr)[-800:]}")
        return r

    def admin(self, *args: str, env: dict[str, str] | None = None, check: bool = True
              ) -> subprocess.CompletedProcess[str]:
        extra: list[str] = []
        for k, v in (env or {}).items():
            extra += ["-e", f"{k}={v}"]
        return self.compose("exec", "-T", *extra, "api", "ab-admin", *args, check=check)

    def scrub(self, text: str) -> str:
        for s in self.secrets:
            text = text.replace(s, "[REDACTED]")
        return text

    def read(self, path: str) -> str:
        return self.compose("exec", "-T", "api", "cat", path).stdout

    def login(self, user: str, pw: str) -> int:
        return httpx.post(f"http://127.0.0.1:{self.port}/v1/auth/login",
                          json={"username": user, "password": pw}, timeout=15).status_code


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    if not _docker_ok():
        pytest.skip("docker compose is not available (SKIPPED, not a pass)")
    p = Project(tmp_path_factory.mktemp("composeit"))
    try:
        p.compose("up", "--build", "--wait", "api", "postgres")
        yield p
    finally:
        r = p.compose("logs", "--no-color", "--tail=150", check=False)
        (ROOT / ".cache").mkdir(exist_ok=True)
        (ROOT / ".cache" / f"{p.name}.log").write_text(p.scrub(r.stdout + r.stderr))
        p.compose("down", "-v", "--remove-orphans", check=False)  # this project only


def _creds(text: str) -> dict[str, str]:
    return dict(line.split("\t", 1) for line in text.splitlines() if "\t" in line)


def test_documented_rotation_works_under_compose_exec(project):
    """The exact documented command: exec into the running api container, no extra env."""
    old = _creds(project.read("/data/credentials.tsv"))
    assert "dev-admin" in old and project.login("dev-admin", old["dev-admin"]) == 200
    key_before = hashlib.sha256(project.read("/data/signing.key").encode()).hexdigest()

    # an active session that rotation must end
    c = httpx.Client(base_url=f"http://127.0.0.1:{project.port}", timeout=15)
    r = c.post("/v1/auth/login", json={"username": "dev-auditor",
                                       "password": old["dev-auditor"]})
    assert r.status_code == 200 and c.get("/v1/auth/me").status_code == 200

    out = project.admin("rotate-dev-credentials", "--out", "/data/credentials-new.tsv")
    assert "KeyError" not in out.stdout + out.stderr
    new = _creds(project.read("/data/credentials-new.tsv"))
    assert set(new) == set(old) and all(new[k] != old[k] for k in new)

    assert project.login("dev-admin", old["dev-admin"]) == 401   # old password stops working
    assert project.login("dev-admin", new["dev-admin"]) == 200   # new password works
    assert c.get("/v1/auth/me").status_code == 401               # existing session ended

    mode = project.compose("exec", "-T", "api", "stat", "-c", "%a",
                           "/data/credentials-new.tsv").stdout.strip()
    assert mode == "600" and stat.S_IMODE(int(mode, 8)) == 0o600

    key_after = hashlib.sha256(project.read("/data/signing.key").encode()).hexdigest()
    assert key_after == key_before                                # signing key preserved
    assert project.compose("exec", "-T", "postgres", "psql", "-U", "ab_owner", "-d", "ab", "-Atc",
                           "select count(*) from events where type='operator.password_rotated'"
                           ).stdout.strip() != "0"
    for s in project.secrets + list(new.values()):
        assert s not in out.stdout and s not in out.stderr


def test_second_rotation_to_same_file_is_refused_and_leaves_it_intact(project):
    before = project.read("/data/credentials-new.tsv")
    r = project.admin("rotate-dev-credentials", "--out", "/data/credentials-new.tsv", check=False)
    assert r.returncode == 3 and "refusing to overwrite" in r.stderr
    assert project.read("/data/credentials-new.tsv") == before


def test_missing_app_password_gives_sanitized_error_without_owner_fallback(project):
    r = project.admin("check-config", env={"AB_APP_DB_PASSWORD": ""}, check=False)
    text = r.stdout + r.stderr
    assert r.returncode == 2 and "configuration error" in text
    assert "AB_APP_DB_PASSWORD" in text and "Traceback" not in text
    for s in project.secrets:
        assert s not in text


def test_owner_role_is_refused_for_admin_commands(project):
    r = project.admin("revoke-sessions", "dev-admin", env={"AB_DB_USER": "ab_owner"}, check=False)
    assert r.returncode == 2 and "Traceback" not in r.stderr


def test_ledger_events_preserved_after_rotation(project):
    time.sleep(1)
    r = project.compose("exec", "-T", "postgres", "psql", "-U", "ab_owner", "-d", "ab", "-Atc",
                        "select count(*) from events")
    assert int(r.stdout.strip()) > 0


def test_api_container_holds_no_owner_password_and_cannot_migrate(project):
    """Phase 005.2: owner-privileged work runs only in the one-shot migrate service."""
    env = project.compose("exec", "-T", "api", "printenv", "POSTGRES_PASSWORD", check=False)
    assert env.returncode != 0 and env.stdout.strip() == ""
    r = project.admin("migrate", check=False)
    assert r.returncode == 2 and "owner password is not configured" in r.stderr
    for s in project.secrets:
        assert s not in r.stdout + r.stderr


def test_migrate_service_completed_and_a_rerun_changes_nothing(project):
    ps = project.compose("ps", "-a", "--format", "json", "migrate").stdout
    rows = [json.loads(line) for line in ps.splitlines() if line.strip().startswith("{")]
    if not rows and ps.strip().startswith("["):
        rows = json.loads(ps)
    assert rows and all(int(r.get("ExitCode", -1)) == 0 for r in rows), ps
    key = hashlib.sha256(project.read("/data/signing.key").encode()).hexdigest()
    creds = project.read("/data/credentials.tsv")
    events = project.compose("exec", "-T", "postgres", "psql", "-U", "ab_owner", "-d", "ab",
                             "-Atc", "select count(*) from events").stdout.strip()
    rerun = project.compose("run", "--rm", "migrate", check=False)
    assert rerun.returncode == 0, project.scrub(rerun.stdout + rerun.stderr)[-500:]
    project.compose("restart", "api")
    project.compose("up", "--wait", "api")
    assert hashlib.sha256(project.read("/data/signing.key").encode()).hexdigest() == key
    assert project.read("/data/credentials.tsv") == creds
    after = project.compose("exec", "-T", "postgres", "psql", "-U", "ab_owner", "-d", "ab",
                            "-Atc", "select count(*) from events").stdout.strip()
    assert int(after) >= int(events)


def test_session_secret_is_created_once_and_private(project):
    mode = project.compose("exec", "-T", "api", "stat", "-c", "%a",
                           "/data/session.secret").stdout.strip()
    assert mode == "600"
    first = project.read("/data/session.secret")
    project.compose("restart", "api")
    project.compose("up", "--wait", "api")
    assert project.read("/data/session.secret") == first


def test_evidence_role_is_provisioned_read_only(project):
    """Phase 005.4: the migrate service creates the ab_evidence password once in the data
    volume and enables its login; the role can read evidence tables only, and cannot write."""
    mode = project.compose("exec", "-T", "api", "stat", "-c", "%a",
                           "/data/evidence-db.secret").stdout.strip()
    assert mode == "600"
    pw = project.read("/data/evidence-db.secret").strip()
    project.secrets.append(pw)
    url = f"postgresql://ab_evidence:{pw}@127.0.0.1:5432/ab"

    def psql(sql: str) -> subprocess.CompletedProcess[str]:
        return project.compose("exec", "-T", "postgres", "psql", url, "-v", "ON_ERROR_STOP=1",
                               "-Atc", sql, check=False)

    ok = psql("select count(*) >= 0 from events")
    assert ok.returncode == 0 and ok.stdout.strip() == "t", project.scrub(ok.stderr)
    for table in ("operators", "operator_sessions", "task_tokens", "signing_keys",
                  "idempotency_keys", "upstreams"):
        r = psql(f"select 1 from {table} limit 1")  # noqa: S608 - fixed table names
        assert r.returncode != 0 and "permission denied" in r.stderr, table
    r = psql("insert into alerts (rule, severity, message, dedupe_key) values"
             " ('x', 'info', 'x', 'evidence-role-write-test')")
    assert r.returncode != 0 and "permission denied" in r.stderr
    # A restart keeps the same password (the file is created once).
    project.compose("up", "--wait", "migrate", check=False)
    assert project.read("/data/evidence-db.secret").strip() == pw


def test_policy_test_cases_save_through_the_api_as_the_app_role(project):
    """Migration 0006: POST /v1/policies/{id}/tests works in the real stack (API runs as
    ab_app). A second save with the same name updates the one row; a role without
    policy_author is refused."""
    # An earlier test in this module rotates every dev password into credentials-new.tsv.
    rotated = project.compose("exec", "-T", "api", "test", "-f", "/data/credentials-new.tsv",
                              check=False).returncode == 0
    creds = _creds(project.read("/data/credentials-new.tsv" if rotated
                                else "/data/credentials.tsv"))
    base = f"http://127.0.0.1:{project.port}"

    def client(user: str) -> tuple[httpx.Client, dict[str, str]]:
        c = httpx.Client(base_url=base, timeout=15)
        r = c.post("/v1/auth/login", json={"username": user, "password": creds[user]})
        assert r.status_code == 200, r.text
        return c, {"X-CSRF-Token": r.json()["csrf_token"]}

    author, h = client("dev-author")
    doc = json.loads((ROOT / "infra" / "dev" / "policy.json").read_text())
    r = author.post("/v1/policies", headers=h, json={"key": f"grant-{uuid.uuid4().hex[:6]}",
                                                     "document": doc})
    assert r.status_code < 300, r.text
    pid = str(uuid.UUID(r.json()["id"]))
    case = {"name": "read-case", "expected_outcome": "deny",
            "input": {"tool": "filesystem__read_file", "arguments": {"path": "/public/a.txt"}}}
    first = author.post(f"/v1/policies/{pid}/tests", headers=h, json=case)
    assert first.status_code == 201, first.text  # failed with 500 before migration 0006
    again = author.post(f"/v1/policies/{pid}/tests", headers=h,
                        json={**case, "expected_outcome": "allow"})
    assert again.status_code == 201, again.text
    run = author.post(f"/v1/policies/{pid}/run-tests", headers=h)
    assert run.status_code == 200, run.text
    results = run.json()["results"]
    assert [x["name"] for x in results] == ["read-case"] and results[0]["expected"] == "allow"
    rows = project.compose("exec", "-T", "postgres", "psql", "-U", "ab_owner", "-d", "ab", "-Atc",
                           f"select count(*) from policy_tests where policy_version_id = '{pid}'",  # noqa: S608 - pid is a parsed UUID
                           ).stdout.strip()
    assert rows == "1"
    auditor, ha = client("dev-auditor")
    assert auditor.post(f"/v1/policies/{pid}/tests", headers=ha, json=case).status_code == 403
