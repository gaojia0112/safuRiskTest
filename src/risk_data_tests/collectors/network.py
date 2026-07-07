from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from playwright.sync_api import Page, Response


class NetworkJsonCollector:
    def __init__(self, page: Page, url_pattern: str) -> None:
        self.page = page
        self.url_regex = re.compile(url_pattern)
        self.responses: list[dict[str, Any]] = []

    def __enter__(self) -> "NetworkJsonCollector":
        self.page.on("response", self._on_response)
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.page.remove_listener("response", self._on_response)

    def _on_response(self, response: Response) -> None:
        if not self.url_regex.search(response.url):
            return
        try:
            text = response.text()
            data = json.loads(text)
        except Exception:
            return
        self.responses.append({"url": response.url, "status": response.status, "json": data})

    def first_json(self, predicate: Callable[[dict[str, Any]], bool] | None = None) -> dict[str, Any]:
        for response in self.responses:
            if predicate is None or predicate(response):
                return response["json"]
        raise AssertionError(f"No network JSON response matched {self.url_regex.pattern}")
