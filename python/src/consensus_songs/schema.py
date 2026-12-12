"""Pydantic data models for pipeline stage checkpoints and frontend data.json payloads."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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


class ParsedEntry(BaseModel):
    """Standardized Stage 1 output record from a per-year BeautifulSoup publication parser."""

    model_config = ConfigDict(extra="forbid")

    source: str
    rank: int | None = Field(default=None, ge=1)
    artist: str
    title: str
    featuring: str | None = None
    review_text: str | None = None
    review_url: str | None = None
    scraped_media: dict[str, str] = Field(default_factory=dict)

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
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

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

    curve_position: float = Field(default=30.0, ge=0.0, le=100.0)
    min_sources: int = Field(default=1, ge=1, le=10)


class ClusterConfig(BaseModel):
    """Publication grouping metadata in data.json."""

    model_config = ConfigDict(extra="forbid")

    name: str
    descriptor: str


class SourceConfig(BaseModel):
    """Per-publication configuration in data.json."""

    model_config = ConfigDict(extra="forbid")

    url: str
    weight: float = Field(ge=0.0, le=1.5)
    cluster: str
    type: Literal["ranked", "unranked"]
    song_count: int = Field(ge=1)
    full_name: str | None = None
    shadow_rank: float | None = Field(default=None, gt=0.0)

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
    rank: int | None = Field(default=None, ge=1)
    uses_shadow_rank: bool | None = None
    quote: str | None = None
    review_url: str | None = None

    @model_validator(mode="after")
    def _check_rank_or_shadow(self) -> SourceCitation:
        if not self.uses_shadow_rank and self.rank is None:
            raise ValueError("Ranked citation must specify rank when uses_shadow_rank is not True")
        return self


class SpotifyMedia(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str


class YouTubeMedia(BaseModel):
    model_config = ConfigDict(extra="forbid")

    video_id: str | None = None
    music_id: str | None = None

    @model_validator(mode="after")
    def _check_at_least_one(self) -> YouTubeMedia:
        if not self.video_id and not self.music_id:
            raise ValueError("YouTubeMedia requires at least one of video_id or music_id")
        return self


class UrlMedia(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str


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


class DataJson(BaseModel):
    """Root frontend payload for site/data/<year>/data.json."""

    model_config = ConfigDict(extra="forbid")

    year: int = Field(ge=2000, le=2100)
    config: AppConfig
    songs: list[Song]
