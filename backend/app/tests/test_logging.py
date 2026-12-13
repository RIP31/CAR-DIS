import json
import logging

from app.core.logging_config import JsonFormatter, RedactionFilter, redact


def test_redaction_patterns() -> None:
    text = (
        "Authorization: Bearer abc.def.ghi user=alice@example.com password=hunter2 "
        "jwt=eyJhbGciOi.eyJzdWIiOi.sig postgresql://u:secret@host/db id 123456789012"
    )
    out = redact(text)
    for secret in ["abc.def.ghi", "alice@example.com", "hunter2", "eyJhbGciOi", "u:secret", "123456789012"]:
        assert secret not in out


def test_json_formatter_redacts_and_keeps_extras() -> None:
    record = logging.makeLogRecord(
        {"name": "t", "levelname": "INFO", "msg": "login for bob@example.com", "args": (), "actor_id": "u-1"}
    )
    RedactionFilter().filter(record)
    payload = json.loads(JsonFormatter().format(record))
    assert payload["message"] == "login for [EMAIL]"
    assert payload["actor_id"] == "u-1"
