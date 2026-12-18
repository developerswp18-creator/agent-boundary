from __future__ import annotations

import copy
import os
import stat

import pytest

pytest.importorskip("jcs")
from agent_boundary.policy.compiler import compile_policy
from agent_boundary.services.ceiling import GrantInvalidError, check_ceiling, validate_grant
from policy_fixtures import policy

GRANT = {"tools": {"filesystem__read_file": {"path_prefixes": ["/public/"]},
                   "postgres__select_rows": {"tables": {"customers": ["id"]}, "max_rows": 10}},
         "budget": {"max_calls": 5}, "ttl_seconds": 60}


def test_valid_grant_is_normalized():
    g = validate_grant(GRANT, 3600)
    assert g["tools"]["filesystem__read_file"]["path_prefixes"] == ["/public/"]
    assert g["budget"] == {"max_calls": 5} and g["ttl_seconds"] == 60


@pytest.mark.parametrize("mutate", [
    lambda g: g.update(extra=1),
    lambda g: g["tools"].update(shell__exec={}),
    lambda g: g["tools"]["filesystem__read_file"].update(path_prefixes=["/a/../b"]),
    lambda g: g["tools"]["filesystem__read_file"].update(path_prefixes=[]),
    lambda g: g["tools"]["filesystem__read_file"].update(unknown=1),
    lambda g: g["tools"]["postgres__select_rows"].update(max_rows=5000),
    lambda g: g["budget"].update(max_calls=0),
    lambda g: g["budget"].update(max_calls=True),
    lambda g: g.update(ttl_seconds=10**6),
    lambda g: g.update(tools={}),
])
def test_invalid_grants_rejected(mutate):
    g = copy.deepcopy(GRANT)
    mutate(g)
    with pytest.raises(GrantInvalidError):
        validate_grant(g, 3600)


def test_ceiling_accepts_covered_and_rejects_uncovered_grants():
    ir = compile_policy(policy()).ir
    ok = validate_grant({"tools": {"filesystem__read_file": {"path_prefixes": ["/public/docs"]}},
                         "budget": {"max_calls": 1}, "ttl_seconds": 10}, 3600)
    check_ceiling(ok, ir)
    bad = validate_grant({"tools": {"filesystem__read_file": {"path_prefixes": ["/other"]}},
                          "budget": {"max_calls": 1}, "ttl_seconds": 10}, 3600)
    with pytest.raises(GrantInvalidError) as exc:
        check_ceiling(bad, ir)
    assert exc.value.code == "grant_exceeds_policy"
    nothing = validate_grant({"tools": {"filesystem__write_file": {"path_prefixes": ["/x/"]}},
                              "budget": {"max_calls": 1}, "ttl_seconds": 10}, 3600)
    p = policy()
    p["rules"] = [r for r in p["rules"] if r["id"] != "R3"]
    with pytest.raises(GrantInvalidError):
        check_ceiling(nothing, compile_policy(p).ir)


def test_signing_key_file_must_not_be_group_or_world_accessible(tmp_path):
    from agent_boundary.evidence.checkpoint import (
        SigningKeyError,
        generate_key_file,
        load_private_key,
    )

    path = tmp_path / "k"
    generate_key_file(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o400
    assert load_private_key(path)
    with pytest.raises(FileExistsError):
        generate_key_file(path)  # never overwrites
    os.chmod(path, 0o644)
    with pytest.raises(SigningKeyError):
        load_private_key(path)
    os.chmod(path, 0o400)
    path.chmod(0o600)
    path.write_text("not base64!!")
    with pytest.raises(SigningKeyError):
        load_private_key(path)
    with pytest.raises(SigningKeyError):
        load_private_key(tmp_path / "missing")
