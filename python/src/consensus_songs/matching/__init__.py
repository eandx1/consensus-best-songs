"""Entity resolution, platform matching, and calibrated match verification."""

from .spotify import (
    CanonicalResolution,
    SpotifyCache,
    audit_canonical_dataframe,
    canonicalize_entries,
    create_clean_spotify_query,
    make_canonical_artist_from_spotify_item,
    make_minimal_artist_key,
    make_minimal_title_key,
    oxford_comma_join,
    resolutions_to_dataframe,
)
from .systemone import (
    SystemOneCache,
    SystemOneClient,
    SystemOneDecision,
)
from .verifier import (
    MatchQuery,
    MatchVerifier,
    RapidFuzzMatchVerifier,
    TrackCandidate,
    VerificationResult,
)

__all__ = [
    "CanonicalResolution",
    "MatchQuery",
    "MatchVerifier",
    "RapidFuzzMatchVerifier",
    "SpotifyCache",
    "SystemOneCache",
    "SystemOneClient",
    "SystemOneDecision",
    "TrackCandidate",
    "VerificationResult",
    "audit_canonical_dataframe",
    "canonicalize_entries",
    "create_clean_spotify_query",
    "make_canonical_artist_from_spotify_item",
    "make_minimal_artist_key",
    "make_minimal_title_key",
    "oxford_comma_join",
    "resolutions_to_dataframe",
]
