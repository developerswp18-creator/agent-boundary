"""EV-08: canonicalization follows RFC 8785 (JCS)."""

from __future__ import annotations

import pytest

pytest.importorskip("jcs")
from agent_boundary.evidence.canonical import CanonicalizationError, canonical_bytes


def test_rfc8785_key_ordering_uses_utf16_code_units():
    # RFC 8785 section 3.2.3: sort by UTF-16 code units. The astral character sorts before U+FB33.
    obj = {"\u20ac": "Euro Sign", "\r": "Carriage Return", "\ufb33": "Hebrew Letter Dalet With Dagesh",
           "1": "One", "\U0001f600": "Emoji: Grinning Face", "\u0080": "Control", "\u00f6": "Latin"}
    out = canonical_bytes(obj).decode("utf-8")
    order = [out.index(f'"{k}"') if k != "\r" else out.index('"\\r"')
             for k in ("\r", "1", "\u0080", "\u00f6", "\u20ac", "\U0001f600", "\ufb33")]
    assert order == sorted(order)


def test_rfc8785_string_escaping_and_literals():
    assert canonical_bytes({"a": "\u000f\n\"\\", "b": [True, False, None, 1, -2, 0]}) == \
        b'{"a":"\\u000f\\n\\"\\\\","b":[true,false,null,1,-2,0]}'


def test_no_whitespace_and_nested_sorting():
    assert canonical_bytes({"b": {"z": 1, "a": 2}, "a": []}) == b'{"a":[],"b":{"a":2,"z":1}}'


@pytest.mark.parametrize("bad", [1.5, {"x": [1.0]}, {1: "a"}, {"s": {1, 2}}, object()])
def test_floats_and_unsupported_types_are_rejected(bad):
    with pytest.raises(CanonicalizationError):
        canonical_bytes(bad)


def test_chain_functions_domain_separation():
    from agent_boundary.evidence.chain import event_hash, genesis_hash

    assert genesis_hash("a") != genesis_hash("b")
    env = {"seq": 1}
    assert event_hash(genesis_hash("a"), env) != event_hash(genesis_hash("b"), env)
    with pytest.raises(ValueError):
        event_hash(b"short", env)
    with pytest.raises(ValueError):
        event_hash(genesis_hash("a"), {"seq": 1, "event_hash": "x"})
