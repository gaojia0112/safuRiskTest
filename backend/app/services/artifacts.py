from __future__ import annotations

import json
from typing import Any

from app.core.config import settings


SENSITIVE_KEYS = ("cookie", "token", "authorization", "csrf", "password", "secret", "fingerprint")


def write_json_artifact(run_id: str, target_id: str, name: str, payload: Any) -> str:
    directory = settings.artifact_dir / "runs" / run_id / target_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(json.dumps(redact(payload), ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if any(part in lowered for part in SENSITIVE_KEYS):
                result[key] = "***REDACTED***"
            else:
                result[key] = redact(item)
        return result
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value
