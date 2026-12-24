"""Evidence upstream output sanitization (AN-06). Pure functions; no database."""

from __future__ import annotations

from ab_upstreams import evidence_server as ev


def test_free_text_is_redacted_bounded_and_marked():
    out = ev._untrusted("mail test.one@example.invalid token=abt_" + "a" * 30 + " " + "z" * 400)
    text = out["untrusted_text"]
    assert "@example.invalid" not in text and "abt_" not in text
    assert len(text) <= ev.MAX_TEXT + 1
    assert ev._untrusted(None) is None


def test_payloads_drop_people_written_fields_and_secrets():
    p = ev._sanitize({"tool": "filesystem__read_file", "note": "private", "reason": "x",
                      "nested": {"objective": "o", "ok": "postgresql://u:pw@h/db"},
                      "rule_ids": ["R4"]})
    assert p == {"tool": "filesystem__read_file", "nested": {"ok": "[redacted]"},
                 "rule_ids": ["R4"]}


def test_call_arguments_are_reduced_to_their_shape():
    assert ev._shape("filesystem__write_file", {"path": "/scratch/a", "content": "secret"}) == {
        "path": "/scratch/a", "content_chars": 6}
    shape = ev._shape("postgres__select_rows", {
        "table": "customers", "columns": ["email"],
        "filters": [{"column": "email", "op": "eq", "value": "test.one@example.invalid"}],
        "limit": 5})
    assert "test.one@example.invalid" not in str(shape)
    assert shape["filter_columns"] == ["email"]
    assert ev._shape("postgres__insert_row", {"table": "notes", "values": {"body": "hi"}})[
        "value_columns"] == ["body"]
