"""Lightweight JSON-based bilingual (VI / EN) localization manager."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class I18n:
    """Loads locales/<lang>.json and resolves keys with safe fallback."""

    SUPPORTED_LANGS = ("vi", "en")

    def __init__(self, locales_dir: Path, initial_lang: str = "vi") -> None:
        self.locales_dir = Path(locales_dir)
        self._catalogs: dict[str, dict[str, str]] = {}
        for code in self.SUPPORTED_LANGS:
            path = self.locales_dir / f"{code}.json"
            if path.is_file():
                try:
                    self._catalogs[code] = json.loads(path.read_text(encoding="utf-8"))
                except Exception:
                    self._catalogs[code] = {}
            else:
                self._catalogs[code] = {}
        self.lang = initial_lang if initial_lang in self.SUPPORTED_LANGS else "vi"

    def set_language(self, lang: str) -> None:
        if lang in self.SUPPORTED_LANGS:
            self.lang = lang

    def toggle(self) -> str:
        self.lang = "en" if self.lang == "vi" else "vi"
        return self.lang

    def t(self, key: str, **kwargs: Any) -> str:
        text = (
            self._catalogs.get(self.lang, {}).get(key)
            or self._catalogs.get("en", {}).get(key)
            or key
        )
        if kwargs:
            try:
                return text.format(**kwargs)
            except Exception:
                return text
        return text

    def catalog(self, lang: str | None = None) -> dict[str, str]:
        """Return a copy of a locale catalog for the WebView frontend."""
        code = lang if lang in self.SUPPORTED_LANGS else self.lang
        return dict(self._catalogs.get(code, {}))

    def all_catalogs(self) -> dict[str, dict[str, str]]:
        return {code: dict(self._catalogs.get(code, {})) for code in self.SUPPORTED_LANGS}
