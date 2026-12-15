"""Render the always-on waiting page from the repository i18n catalogs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

LOCALES = ("ru", "ro", "en")


def render(app_url: str, template: Path, catalog_dir: Path, output: Path) -> None:
    translations: dict[str, dict[str, str]] = {}
    for locale in LOCALES:
        catalog = json.loads((catalog_dir / f"{locale}.json").read_text(encoding="utf-8"))
        translations[locale] = {
            key: value for key, value in catalog.items() if key.startswith("wake.")
        }
    html = template.read_text(encoding="utf-8")
    html = html.replace("__APP_URL__", app_url.rstrip("/"))
    html = html.replace(
        "/*__WAKE_I18N__*/",
        json.dumps(translations, ensure_ascii=False, separators=(",", ":")),
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Render the StaffLoop waiting page.")
    parser.add_argument("--app-url", required=True)
    parser.add_argument("--template", default="scripts/azure/wait/index.html.tmpl")
    parser.add_argument("--catalog-dir", default="config/i18n")
    parser.add_argument("--out", default="var/wait/index.html")
    args = parser.parse_args()
    render(
        args.app_url,
        Path(args.template),
        Path(args.catalog_dir),
        Path(args.out),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
