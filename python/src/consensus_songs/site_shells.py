"""Generate and verify thin per-year static HTML shells and ``sitemap.xml``."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

_TEMPLATE_YEAR = 2026
CANONICAL_ORIGIN = "https://www.thestereorecord.com"


def _validate_year(year: int) -> int:
    if isinstance(year, bool) or not isinstance(year, int):
        raise ValueError(f"year must be an int, got {year!r}")
    if not (2000 <= year <= 2100):
        raise ValueError(f"year must be between 2000 and 2100, got {year!r}")
    return year


def render_year_html(template_html: str, year: int) -> str:
    """Transform ``site/index.html`` into a deterministic static shell for ``year``."""
    target_year = _validate_year(year)
    if target_year == _TEMPLATE_YEAR:
        return template_html

    replacements = (
        (
            f"{CANONICAL_ORIGIN}/{_TEMPLATE_YEAR}/",
            f"{CANONICAL_ORIGIN}/{target_year}/",
        ),
        (
            f"/data/{_TEMPLATE_YEAR}/data.json",
            f"/data/{target_year}/data.json",
        ),
        (f"Best Songs {_TEMPLATE_YEAR}", f"Best Songs {target_year}"),
        (f"top songs of {_TEMPLATE_YEAR}", f"top songs of {target_year}"),
        (
            f'<span id="site-year-pill" class="year-pill js-year-text">{_TEMPLATE_YEAR}</span>',
            f'<span id="site-year-pill" class="year-pill js-year-text">{target_year}</span>',
        ),
        (
            f">{_TEMPLATE_YEAR}</button>",
            f">{target_year}</button>",
        ),
        (
            f'<span class="js-year-text">{_TEMPLATE_YEAR}</span>',
            f'<span class="js-year-text">{target_year}</span>',
        ),
    )

    rendered = template_html
    for old, new in replacements:
        rendered = rendered.replace(old, new)
    return rendered


def render_sitemap_xml(years: list[int]) -> str:
    """Render a deterministic ``sitemap.xml`` listing canonical per-year URLs."""
    if not years:
        raise ValueError("years must be non-empty")
    validated = [_validate_year(year) for year in years]
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for year in validated:
        lines.append("  <url>")
        lines.append(f"    <loc>{CANONICAL_ORIGIN}/{year}/</loc>")
        lines.append("  </url>")
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def _load_manifest_years(manifest_path: Path) -> list[int]:
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing years manifest: {manifest_path}")
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{manifest_path} must be a non-empty JSON list")
    years: list[int] = []
    for entry in raw:
        if not isinstance(entry, dict) or "year" not in entry:
            raise ValueError(f"Invalid year entry in {manifest_path}: {entry!r}")
        years.append(_validate_year(entry["year"]))
    return years


def sync_year_html_shells(site_dir: Path) -> list[Path]:
    """Write ``site/<year>/index.html`` and ``site/sitemap.xml`` from ``site/data/years.json``."""
    site_path = Path(site_dir)
    template_path = site_path / "index.html"
    if not template_path.is_file():
        raise FileNotFoundError(f"Missing template HTML: {template_path}")

    template_html = template_path.read_text(encoding="utf-8")
    years = _load_manifest_years(site_path / "data" / "years.json")

    written: list[Path] = []
    for year in years:
        out_dir = site_path / str(year)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / "index.html"
        out_path.write_text(render_year_html(template_html, year), encoding="utf-8")
        written.append(out_path)

    sitemap_path = site_path / "sitemap.xml"
    sitemap_path.write_text(render_sitemap_xml(years), encoding="utf-8")
    written.append(sitemap_path)
    return written


def check_year_html_shells(site_dir: Path) -> list[Path]:
    """Return any per-year shell paths or ``sitemap.xml`` missing or out of sync."""
    site_path = Path(site_dir)
    template_path = site_path / "index.html"
    if not template_path.is_file():
        raise FileNotFoundError(f"Missing template HTML: {template_path}")

    template_html = template_path.read_text(encoding="utf-8")
    years = _load_manifest_years(site_path / "data" / "years.json")

    mismatched: list[Path] = []
    for year in years:
        shell_path = site_path / str(year) / "index.html"
        expected = render_year_html(template_html, year)
        if not shell_path.is_file() or shell_path.read_text(encoding="utf-8") != expected:
            mismatched.append(shell_path)

    sitemap_path = site_path / "sitemap.xml"
    expected_sitemap = render_sitemap_xml(years)
    if not sitemap_path.is_file() or sitemap_path.read_text(encoding="utf-8") != expected_sitemap:
        mismatched.append(sitemap_path)
    return mismatched


def _cli_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate or verify per-year static HTML shells from site/index.html."
    )
    parser.add_argument(
        "site_dir",
        nargs="?",
        default=str(Path(__file__).resolve().parents[3] / "site"),
        help="Path to the static site root directory (default: repo site/).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify on-disk per-year shells match render_year_html() without writing.",
    )
    args = parser.parse_args(argv)
    site_path = Path(args.site_dir).resolve()

    if args.check:
        mismatched = check_year_html_shells(site_path)
        if mismatched:
            for path in mismatched:
                print(f"Out of sync: {path}")
            return 1
        print(f"All per-year HTML shells in {site_path} are in sync.")
        return 0

    written = sync_year_html_shells(site_path)
    for path in written:
        print(f"Synced {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli_main())
