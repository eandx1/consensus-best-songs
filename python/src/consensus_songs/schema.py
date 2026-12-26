"""Pydantic data models for pipeline stage checkpoints and frontend data.json payloads."""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)

ScrapedMediaKey = Literal[
    "spotify",
    "youtube",
    "apple_music",
    "bandcamp",
    "soundcloud",
]

ALLOWED_SCRAPED_MEDIA_KEYS: frozenset[str] = frozenset(
    {"spotify", "youtube", "apple_music", "bandcamp", "soundcloud"}
)


def _strip_optional_str(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _require_non_empty_str(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Field must not be empty")
    return cleaned


def _require_http_url(value: str) -> str:
    cleaned = value.strip()
    if not cleaned.startswith(("https://", "http://")):
        raise ValueError(f"URL must start with 'https://' or 'http://', got {value!r}")
    return cleaned


def _normalize_rank_value(value: object) -> int | float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("rank must be a number, not bool")  # noqa: TRY004
    if isinstance(value, int):
        if value < 1:
            raise ValueError(f"rank must be >= 1.0, got {value!r}")
        return value
    try:
        f_val = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid rank value {value!r}") from exc
    if not math.isfinite(f_val) or f_val < 1.0:
        raise ValueError(f"rank must be finite and >= 1.0, got {value!r}")
    rounded = round(f_val, 4)
    if rounded.is_integer():
        return int(rounded)
    return rounded


class ParsedEntry(BaseModel):
    """Standardized Stage 1 output record from a per-year BeautifulSoup publication parser."""

    model_config = ConfigDict(extra="forbid")

    source: str
    rank: int | float | None = Field(default=None, ge=1.0, allow_inf_nan=False)
    artist: str
    title: str
    featuring: str | None = None
    review_text: str | None = None
    review_url: str | None = None
    scraped_media: dict[str, str] = Field(default_factory=dict)

    @field_validator("rank", mode="before")
    @classmethod
    def _validate_rank(cls, value: object) -> int | float | None:
        return _normalize_rank_value(value)

    @field_validator("source", "artist", "title")
    @classmethod
    def _validate_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be empty")
        return cleaned

    @field_validator("featuring", "review_text", "review_url")
    @classmethod
    def _normalize_optional_str(cls, value: str | None) -> str | None:
        return _strip_optional_str(value)

    @field_validator("scraped_media")
    @classmethod
    def _validate_scraped_media(cls, value: dict[str, str]) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for k, v in value.items():
            if k not in ALLOWED_SCRAPED_MEDIA_KEYS:
                raise ValueError(
                    f"Unsupported scraped_media key {k!r}; expected one of {sorted(ALLOWED_SCRAPED_MEDIA_KEYS)}"
                )
            sv = v.strip()
            if sv:
                cleaned[k] = sv
        return cleaned


class RankingConfig(BaseModel):
    """Default ranking curve and filter parameters in data.json."""

    model_config = ConfigDict(extra="forbid")

    curve_position: float = Field(default=25.0, ge=0.0, le=100.0, allow_inf_nan=False)
    min_sources: int = Field(default=1, ge=1, le=10)
    artist_boost: bool = Field(default=False)
    one_per_artist: bool = Field(default=False)


class ClusterConfig(BaseModel):
    """Publication grouping metadata in data.json."""

    model_config = ConfigDict(extra="forbid")

    name: str
    descriptor: str


class SourceConfig(BaseModel):
    """Per-publication configuration in data.json."""

    model_config = ConfigDict(extra="forbid")

    url: str
    weight: float = Field(ge=0.0, le=1.5, allow_inf_nan=False)
    cluster: str
    type: Literal["ranked", "unranked"]
    song_count: int = Field(ge=1)
    full_name: str | None = None
    card_name: str | None = None
    badge_label: str | None = None
    note: str | None = None
    shadow_rank: float | None = Field(default=None, ge=1.0, le=100.0, allow_inf_nan=False)

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        return _require_http_url(value)

    @field_validator("card_name", "badge_label", "note")
    @classmethod
    def _normalize_optional_str(cls, value: str | None) -> str | None:
        return _strip_optional_str(value)

    @model_validator(mode="after")
    def _check_shadow_rank(self) -> SourceConfig:
        if self.type == "unranked" and self.shadow_rank is None:
            raise ValueError("shadow_rank is required when source type == 'unranked'")
        return self


class AppConfig(BaseModel):
    """Top-level config block in data.json."""

    model_config = ConfigDict(extra="forbid")

    ranking: RankingConfig
    clusters: dict[str, ClusterConfig]
    sources: dict[str, SourceConfig]
    edition_note: str | None = None

    @field_validator("edition_note")
    @classmethod
    def _normalize_edition_note(cls, value: str | None) -> str | None:
        return _strip_optional_str(value)

    @model_validator(mode="after")
    def _check_source_clusters(self) -> AppConfig:
        for src_key, src_cfg in self.sources.items():
            if src_cfg.cluster not in self.clusters:
                raise ValueError(
                    f"Source {src_key!r} references unknown cluster {src_cfg.cluster!r}"
                )
        return self


class SourceCitation(BaseModel):
    """A publication's citation of a canonical song in data.json."""

    model_config = ConfigDict(extra="forbid")

    name: str
    rank: int | float | None = Field(default=None, ge=1.0, allow_inf_nan=False)
    uses_shadow_rank: bool | None = None
    quote: str | None = None
    review_url: str | None = None

    @field_validator("rank", mode="before")
    @classmethod
    def _validate_rank(cls, value: object) -> int | float | None:
        return _normalize_rank_value(value)

    @model_validator(mode="after")
    def _check_rank_or_shadow(self) -> SourceCitation:
        if not self.uses_shadow_rank and self.rank is None:
            raise ValueError("Ranked citation must specify rank when uses_shadow_rank is not True")
        return self


class SpotifyMedia(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str

    @field_validator("id")
    @classmethod
    def _validate_id(cls, value: str) -> str:
        return _require_non_empty_str(value)


class YouTubeMedia(BaseModel):
    model_config = ConfigDict(extra="forbid")

    video_id: str | None = None
    music_id: str | None = None

    @field_validator("video_id", "music_id")
    @classmethod
    def _normalize_optional_id(cls, value: str | None) -> str | None:
        return _strip_optional_str(value)

    @model_validator(mode="after")
    def _check_at_least_one(self) -> YouTubeMedia:
        if not self.video_id and not self.music_id:
            raise ValueError("YouTubeMedia requires at least one of video_id or music_id")
        return self


class UrlMedia(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        return _require_http_url(value)


class SongMedia(BaseModel):
    """Platform links and IDs for a canonical song in data.json."""

    model_config = ConfigDict(extra="forbid")

    spotify: SpotifyMedia | None = None
    youtube: YouTubeMedia | None = None
    apple: UrlMedia | None = None
    bandcamp: UrlMedia | None = None
    soundcloud: UrlMedia | None = None
    other: UrlMedia | None = None


class Song(BaseModel):
    """Canonical aggregated song entry in data.json."""

    model_config = ConfigDict(extra="forbid")

    id: str
    artist: str
    artist_id: str | None = None
    name: str
    list_count: int = Field(ge=1)
    genres: str | None = None
    sources: list[SourceCitation]
    media: SongMedia = Field(default_factory=SongMedia)

    @field_validator("id", "artist", "name")
    @classmethod
    def _validate_non_empty(cls, value: str) -> str:
        return _require_non_empty_str(value)


class DataJson(BaseModel):
    """Root frontend payload for site/data/<year>/data.json."""

    model_config = ConfigDict(extra="forbid")

    year: int = Field(ge=2000, le=2100)
    config: AppConfig
    songs: list[Song]

    @model_validator(mode="after")
    def _check_cross_referential_integrity(self) -> DataJson:
        seen_ids: set[str] = set()

        for song in self.songs:
            if song.id in seen_ids:
                raise ValueError(f"Duplicate song id {song.id!r} in DataJson")
            seen_ids.add(song.id)

            if song.list_count != len(song.sources):
                raise ValueError(
                    f"Song {song.id!r} has list_count={song.list_count} != len(sources)={len(song.sources)}"
                )

            seen_song_sources: set[str] = set()
            for cit in song.sources:
                if cit.name not in self.config.sources:
                    raise ValueError(
                        f"Song {song.id!r} references unknown source {cit.name!r}"
                    )
                if cit.name in seen_song_sources:
                    raise ValueError(
                        f"Song {song.id!r} has duplicate citation from source {cit.name!r}"
                    )
                seen_song_sources.add(cit.name)

                src_cfg = self.config.sources[cit.name]
                if cit.uses_shadow_rank and src_cfg.shadow_rank is None:
                    raise ValueError(
                        f"Song {song.id!r} uses_shadow_rank on {cit.name!r}, which defines no shadow_rank"
                    )

        return self


class YearManifestEntry(BaseModel):
    """Entry in site/data/years.json indexing an available year payload."""

    model_config = ConfigDict(extra="forbid")

    year: int = Field(ge=2000, le=2100)
    label: str
    default: bool = False
    data_path: str

    @field_validator("label", "data_path")
    @classmethod
    def _validate_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be empty")
        return cleaned


class CrossYearCitation(BaseModel):
    """Non-overlapping prior-year citation stub for a cross-year split song."""

    model_config = ConfigDict(extra="forbid")

    source_key: str
    effective_rank: float = Field(ge=1.0, allow_inf_nan=False)
    weight: float = Field(ge=0.0, le=1.5, allow_inf_nan=False)
    badge: str

    @field_validator("source_key", "badge")
    @classmethod
    def _validate_non_empty_str(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be empty")
        return cleaned


class CrossYearSongSplit(BaseModel):
    """Prior-year citation stubs for a current-year song split across year - 1 and year."""

    model_config = ConfigDict(extra="forbid")

    song_id: str
    prior_citations: list[CrossYearCitation] = Field(min_length=1)

    @field_validator("song_id")
    @classmethod
    def _validate_song_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("song_id must not be empty")
        return cleaned


class CrossYearJson(BaseModel):
    """Optional sidecar site/data/<year>/cross_year.json looking back one year (year - 1)."""

    model_config = ConfigDict(extra="forbid")

    year: int = Field(ge=2001, le=2100)
    prior_year: int = Field(ge=2000, le=2099)
    songs: list[CrossYearSongSplit]

    @model_validator(mode="after")
    def _check_prior_year_and_uniqueness(self) -> CrossYearJson:
        if self.prior_year != self.year - 1:
            raise ValueError(
                f"CrossYearJson prior_year ({self.prior_year}) must equal year - 1 ({self.year - 1})"
            )
        seen_ids: set[str] = set()
        for item in self.songs:
            if item.song_id in seen_ids:
                raise ValueError(f"Duplicate song_id {item.song_id!r} in CrossYearJson")
            seen_ids.add(item.song_id)
            seen_srcs: set[str] = set()
            for cit in item.prior_citations:
                if cit.source_key in seen_srcs:
                    raise ValueError(
                        f"Duplicate prior source_key {cit.source_key!r} on song {item.song_id!r}"
                    )
                seen_srcs.add(cit.source_key)
        return self


_YEARS_MANIFEST_ADAPTER = TypeAdapter(list[YearManifestEntry])


def validate_site_data_dir(site_dir: Path) -> dict[int, DataJson]:
    """Validate ``site/data/years.json`` and every ``site/data/*/data.json`` payload on disk."""
    data_dir = site_dir / "data"
    manifest_path = data_dir / "years.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing years manifest: {manifest_path}")

    entries = _YEARS_MANIFEST_ADAPTER.validate_json(manifest_path.read_bytes())
    if not entries:
        raise ValueError(f"{manifest_path} must list at least one year")

    default_entries = [e for e in entries if e.default]
    if len(default_entries) != 1:
        raise ValueError(
            f"{manifest_path} must have exactly one default=true entry; found {len(default_entries)}"
        )

    seen_years: set[int] = set()
    manifest_files: set[Path] = set()
    validated: dict[int, DataJson] = {}

    for entry in entries:
        if entry.year in seen_years:
            raise ValueError(f"Duplicate year {entry.year} in {manifest_path}")
        seen_years.add(entry.year)

        rel_path = entry.data_path.lstrip("/")
        payload_path = (site_dir / rel_path).resolve()
        if not payload_path.is_file():
            raise FileNotFoundError(
                f"years.json entry for {entry.year} points to missing file: {payload_path}"
            )
        manifest_files.add(payload_path)

        # Verify strict JSON syntax (rejecting NaN/Infinity) before Pydantic validation
        json.loads(
            payload_path.read_text(encoding="utf-8"),
            parse_constant=lambda c, p=payload_path: (_ for _ in ()).throw(
                ValueError(f"Invalid JSON constant {c!r} in {p}")
            ),
        )
        payload = DataJson.model_validate_json(payload_path.read_bytes())
        if payload.year != entry.year:
            raise ValueError(
                f"{payload_path} declares year={payload.year}, expected {entry.year} from years.json"
            )

        actual_counts: Counter[str] = Counter(
            cit.name for song in payload.songs for cit in song.sources
        )
        for src_key, src_cfg in payload.config.sources.items():
            if actual_counts[src_key] != src_cfg.song_count:
                raise ValueError(
                    f"{payload_path} source {src_key!r} declares song_count={src_cfg.song_count}, "
                    f"found {actual_counts[src_key]} citations across songs"
                )

        validated[entry.year] = payload

    on_disk_files = {p.resolve() for p in data_dir.glob("*/data.json")}
    unindexed = on_disk_files - manifest_files
    if unindexed:
        names = ", ".join(str(p.relative_to(site_dir)) for p in sorted(unindexed))
        raise ValueError(f"Found data.json file(s) not indexed in years.json: {names}")

    # Validate any optional site/data/<year>/cross_year.json sidecars
    for cross_path in sorted(data_dir.glob("*/cross_year.json")):
        json.loads(
            cross_path.read_text(encoding="utf-8"),
            parse_constant=lambda c, p=cross_path: (_ for _ in ()).throw(
                ValueError(f"Invalid JSON constant {c!r} in {p}")
            ),
        )
        cross = CrossYearJson.model_validate_json(cross_path.read_bytes())
        if cross_path.parent.name != str(cross.year):
            raise ValueError(
                f"{cross_path} resides in directory {cross_path.parent.name!r}, expected {str(cross.year)!r}"
            )
        if cross.year not in validated:
            raise ValueError(f"{cross_path} declares year={cross.year} not present in years.json")
        if cross.prior_year not in validated:
            raise ValueError(
                f"{cross_path} declares prior_year={cross.prior_year} not present in years.json"
            )
        curr_songs_by_id = {s.id: s for s in validated[cross.year].songs}
        for item in cross.songs:
            curr_song = curr_songs_by_id.get(item.song_id)
            if curr_song is None:
                raise ValueError(
                    f"{cross_path} references unknown song_id {item.song_id!r} for year {cross.year}"
                )
            curr_sources = {c.name for c in curr_song.sources}
            overlap = curr_sources & {c.source_key for c in item.prior_citations}
            if overlap:
                raise ValueError(
                    f"{cross_path} song {item.song_id!r} has non-deduplicated source(s) {sorted(overlap)}"
                )

    return validated


def _cli_main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    site_dir = (
        Path(args[0]).resolve()
        if args
        else Path(__file__).resolve().parents[3] / "site"
    )
    validated = validate_site_data_dir(site_dir)
    for year, payload in sorted(validated.items()):
        print(
            f"Validated {year}/data.json: {len(payload.songs):,} songs, "
            f"{len(payload.config.sources)} sources, "
            f"{len(payload.config.clusters)} clusters"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli_main())
