"""System One (`/v1/systemone`) multi-candidate verifier client for TypeSafe Jev."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from consensus_songs.matching.verifier import (
    MatchQuery,
    TrackCandidate,
    VerificationResult,
    VerificationStatus,
)

TYPESAFE_SYSTEMONE_URL = "https://api.typesafe.ai/v1/systemone"

def make_spotify_best_candidate_instructions(target_year: int = 2026) -> str:
    """Build the System One `best_candidate` prompt instructions for a given `target_year`."""
    return (
        f"Select the Spotify candidate in spotify_candidates that matches target_song from a {target_year} "
        "'Best Songs of the Year' critic list, or 'none' if target_song is not among the candidates. "
        "Account for translated or romanized titles (e.g. Japanese or Italian to English), leading "
        "'The', soundtrack subtitles, classical composer/work prefixes, minor artist spelling typos, "
        "and featured-artist billing differences. Reject different songs by the same artist, older "
        "unrelated catalog tracks with partial word overlap, and tribute/karaoke covers. When multiple "
        "candidates match the same song, prefer playable, explicit: true, standard non-extended mixes."
    )


BEST_CANDIDATE_INSTRUCTIONS = make_spotify_best_candidate_instructions(2026)

IS_SAME_SONG_INSTRUCTIONS = (
    "Does at least one candidate in spotify_candidates represent the same underlying song by the "
    "target artist as target_song (accounting for translated/romanized titles, leading 'The', "
    "soundtrack subtitles, or classical work prefixes—not a different song, an older unrelated "
    "catalog track, or a tribute/karaoke cover)?"
)

IS_EXACT_VERSION_INSTRUCTIONS = (
    "Does spotify_candidates contain a matching candidate for target_song that also matches its "
    "recording version—with no unrequested Live, Demo, Acoustic, Extended Mix, or guest-remix "
    "difference relative to target_song?"
)


def abbreviate_review_text(review_text: str | None, max_chars: int = 4000) -> str | None:
    """Normalize whitespace on a critic review blurb, trimming at a word boundary only past `max_chars`."""
    if not review_text:
        return None
    cleaned = " ".join(review_text.split()).strip()
    if not cleaned:
        return None
    if len(cleaned) <= max_chars:
        return cleaned
    cut = cleaned[:max_chars].rsplit(" ", 1)[0].strip()
    return f"{cut}..." if cut else f"{cleaned[:max_chars]}..."


def build_spotify_systemone_payload(
    query: MatchQuery,
    candidates: list[TrackCandidate],
    *,
    review_text: str | None = None,
    model: str = "jev-latest",
    max_review_chars: int = 4000,
) -> dict[str, Any]:
    """Construct a deterministic `/v1/systemone` JSON payload for `query` + top Spotify candidates."""
    state_obj = {
        "target_song": {
            "artist": query.artist,
            "title": query.title,
            "featuring": query.featuring,
            "list_year": query.target_year,
            "review_excerpt": abbreviate_review_text(review_text, max_chars=max_review_chars),
        },
        "spotify_candidates": [
            {
                "id": f"cand_{idx}",
                "artists": list(cand.artist_names),
                "title": cand.title,
                "release_date": cand.release_date,
                "explicit": cand.explicit,
                "is_playable": cand.is_playable,
                "popularity": cand.popularity,
            }
            for idx, cand in enumerate(candidates, start=1)
        ],
    }

    criteria: dict[str, str] = {}
    for idx, cand in enumerate(candidates, start=1):
        artists_str = ", ".join(cand.artist_names)
        criteria[f"cand_{idx}"] = (
            f"{artists_str} — {cand.title} "
            f"(release: {cand.release_date or 'unknown'}, explicit: {cand.explicit}, "
            f"playable: {cand.is_playable})"
        )
    criteria["none"] = (
        "None of the candidates is the target song (missing from Spotify, different song, "
        "unrelated older catalog track, or tribute/karaoke cover)"
    )

    return {
        "model": model,
        "state": json.dumps(state_obj, ensure_ascii=False, separators=(",", ":")),
        "questions": {
            "best_candidate": {
                "type": "choice",
                "instructions": make_spotify_best_candidate_instructions(query.target_year),
                "criteria": criteria,
            },
            "is_same_song": {
                "type": "noul",
                "instructions": IS_SAME_SONG_INSTRUCTIONS,
            },
            "is_exact_version": {
                "type": "noul",
                "instructions": IS_EXACT_VERSION_INSTRUCTIONS,
            },
        },
    }


def compute_payload_cache_key(payload: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 key over `(model, state, questions)`."""
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class SystemOneCache:
    """Thread-safe persistent atomic JSON cache for `/v1/systemone` requests & responses."""

    def __init__(self, cache_path: Path, autosave_every: int = 25) -> None:
        self.cache_path = cache_path
        self.autosave_every = autosave_every
        self._lock = threading.Lock()
        self._data: dict[str, dict[str, Any]] = {}
        self._dirty_writes = 0
        if cache_path.exists():
            self._data = json.loads(cache_path.read_text(encoding="utf-8"))

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)

    def get(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            return entry.get("response", entry)

    def put(self, key: str, response: dict[str, Any], meta: dict[str, Any] | None = None) -> None:
        record = {"meta": meta or {}, "response": response}
        should_save = False
        with self._lock:
            if key not in self._data or self._data[key].get("response") != response:
                self._data[key] = record
                self._dirty_writes += 1
                if self._dirty_writes >= self.autosave_every:
                    should_save = True
        if should_save:
            self.save()

    def save(self) -> None:
        with self._lock:
            if self._dirty_writes == 0 and self.cache_path.exists():
                return
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.cache_path.with_suffix(".json.tmp")
            tmp_path.write_text(
                json.dumps(self._data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            os.replace(tmp_path, self.cache_path)
            self._dirty_writes = 0


@dataclass(frozen=True)
class SystemOneDecision:
    """Parsed multi-question decision returned by `/v1/systemone` for one song query."""

    selected_candidate: TrackCandidate | None
    selected_choice_key: str
    choice_probability: float
    none_probability: float
    same_song_probability: float
    exact_version_probability: float
    verification: VerificationResult
    model_used: str
    input_tokens: int = 0
    output_tokens: int = 0
    from_cache: bool = False


def parse_systemone_response(
    response_json: dict[str, Any],
    candidates: list[TrackCandidate],
    *,
    from_cache: bool = False,
    accept_same_song_threshold: float = 0.85,
    accept_exact_version_threshold: float = 0.50,
    review_same_song_threshold: float = 0.50,
) -> SystemOneDecision:
    """Translate raw `/v1/systemone` `answers` into a calibrated `SystemOneDecision`."""
    answers = response_json.get("answers") or {}
    best_ans = answers.get("best_candidate") or {}
    same_ans = answers.get("is_same_song") or {}
    exact_ans = answers.get("is_exact_version") or {}

    chosen_key = str(best_ans.get("choice") or "none")
    probs = best_ans.get("probabilities") or {}
    choice_prob = float(probs.get(chosen_key, best_ans.get("confidence", 0.0)) or 0.0)
    none_prob = float(probs.get("none", 1.0 if chosen_key == "none" else 0.0) or 0.0)
    same_prob = float(same_ans.get("noul", 0.0) or 0.0)
    exact_prob = float(exact_ans.get("noul", 0.0) or 0.0)

    usage = response_json.get("usage") or {}
    in_tok = int(usage.get("input_tokens", 0) or 0)
    out_tok = int(usage.get("output_tokens", 0) or 0)
    model_used = str(response_json.get("model") or "")

    cand_map = {f"cand_{idx}": cand for idx, cand in enumerate(candidates, start=1)}
    selected = cand_map.get(chosen_key)

    warnings: list[str] = []
    if selected is None or chosen_key == "none" or same_prob < review_same_song_threshold:
        prob = round(min(0.49, same_prob, max(0.0, 1.0 - none_prob)), 4)
        ver = VerificationResult(
            probability=prob,
            status="rejected",
            reason=(
                f"systemone_rejected(choice={chosen_key},same={same_prob:.2f},"
                f"none={none_prob:.2f})"
            ),
            warnings=tuple(warnings),
        )
        return SystemOneDecision(
            selected_candidate=selected,
            selected_choice_key=chosen_key,
            choice_probability=round(choice_prob, 4),
            none_probability=round(none_prob, 4),
            same_song_probability=round(same_prob, 4),
            exact_version_probability=round(exact_prob, 4),
            verification=ver,
            model_used=model_used,
            input_tokens=in_tok,
            output_tokens=out_tok,
            from_cache=from_cache,
        )

    # Upgrade to an explicit playable sibling in the same candidate set if it shares the exact ISRC
    if not selected.explicit and selected.isrc:
        for idx, alt in enumerate(candidates, start=1):
            if alt.isrc == selected.isrc and alt.is_playable and alt.explicit:
                selected = alt
                chosen_key = f"cand_{idx}"
                warnings.append("upgraded_to_same_isrc_explicit")
                break

    any_match_prob = max(choice_prob, 1.0 - none_prob)
    if (
        same_prob >= accept_same_song_threshold
        and exact_prob >= accept_exact_version_threshold
        and none_prob < 0.50
    ):
        status: VerificationStatus = "accepted"
        combined = max(0.95, 0.45 * any_match_prob + 0.35 * same_prob + 0.20 * exact_prob)
        reason = (
            f"systemone_accepted(choice={chosen_key}:{choice_prob:.2f},"
            f"same={same_prob:.2f},exact={exact_prob:.2f})"
        )
    else:
        status = "review"
        if same_prob >= 0.85 and exact_prob < accept_exact_version_threshold:
            warnings.append("version_variant")
        combined = min(
            0.94,
            max(0.50, 0.45 * same_prob + 0.35 * any_match_prob + 0.20 * exact_prob),
        )
        reason = (
            f"systemone_review(choice={chosen_key}:{choice_prob:.2f},"
            f"same={same_prob:.2f},exact={exact_prob:.2f})"
        )

    ver = VerificationResult(
        probability=round(min(1.0, combined), 4),
        status=status,
        reason=reason,
        warnings=tuple(warnings),
    )
    return SystemOneDecision(
        selected_candidate=selected,
        selected_choice_key=chosen_key,
        choice_probability=round(choice_prob, 4),
        none_probability=round(none_prob, 4),
        same_song_probability=round(same_prob, 4),
        exact_version_probability=round(exact_prob, 4),
        verification=ver,
        model_used=model_used,
        input_tokens=in_tok,
        output_tokens=out_tok,
        from_cache=from_cache,
    )


class SystemOneClient:
    """Cached HTTP client for TypeSafe Jev (`api.typesafe.ai/v1/systemone`)."""

    def __init__(
        self,
        *,
        cache: SystemOneCache,
        api_url: str = TYPESAFE_SYSTEMONE_URL,
        api_key: str | None = None,
        model: str = "jev-latest",
        timeout: float = 45.0,
        max_retries: int = 3,
    ) -> None:
        self.cache = cache
        self.api_url = api_url
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries

    def query_payload(
        self,
        payload: dict[str, Any],
        *,
        meta: dict[str, Any] | None = None,
        offline_only: bool = False,
    ) -> tuple[dict[str, Any], bool]:
        """Execute or fetch from cache a raw `/v1/systemone` JSON payload, returning `(response, from_cache)`."""
        cache_key = compute_payload_cache_key(payload)
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached, True

        if offline_only:
            label = f"{(meta or {}).get('artist', '?')} — {(meta or {}).get('title', '?')}"
            raise RuntimeError(f"SystemOne cache miss in offline mode for {label}")

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                resp = requests.post(
                    self.api_url,
                    headers=headers,
                    json=payload,
                    timeout=self.timeout,
                )
                if resp.status_code in (429, 500, 502, 503, 504) and attempt + 1 < self.max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                resp.raise_for_status()
                resp_json = resp.json()
                self.cache.put(cache_key, resp_json, meta=meta)
                return resp_json, False
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
                last_err = exc
                if attempt + 1 < self.max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                raise
        assert last_err is not None
        raise last_err

    def evaluate_candidates(
        self,
        query: MatchQuery,
        candidates: list[TrackCandidate],
        *,
        review_text: str | None = None,
        offline_only: bool = False,
    ) -> SystemOneDecision:
        if not candidates:
            return SystemOneDecision(
                selected_candidate=None,
                selected_choice_key="none",
                choice_probability=1.0,
                none_probability=1.0,
                same_song_probability=0.0,
                exact_version_probability=0.0,
                verification=VerificationResult(
                    probability=0.0,
                    status="rejected",
                    reason="no_spotify_results",
                ),
                model_used="deterministic_empty",
                from_cache=True,
            )

        payload = build_spotify_systemone_payload(
            query,
            candidates,
            review_text=review_text,
            model=self.model,
        )
        resp_json, from_cache = self.query_payload(
            payload,
            meta={
                "artist": query.artist,
                "title": query.title,
                "featuring": query.featuring,
                "candidate_count": len(candidates),
            },
            offline_only=offline_only,
        )
        return parse_systemone_response(resp_json, candidates, from_cache=from_cache)

    def evaluate_batch(
        self,
        tasks: list[tuple[str, MatchQuery, list[TrackCandidate], str | None]],
        *,
        max_workers: int = 8,
        offline_only: bool = False,
    ) -> dict[str, SystemOneDecision]:
        """Evaluate `(task_id, query, candidates, review_text)` items concurrently and save cache."""
        results: dict[str, SystemOneDecision] = {}
        try:
            if max_workers <= 1:
                for task_id, query, cands, review_text in tasks:
                    results[task_id] = self.evaluate_candidates(
                        query,
                        cands,
                        review_text=review_text,
                        offline_only=offline_only,
                    )
            else:
                with ThreadPoolExecutor(max_workers=max_workers) as pool:
                    fut_to_id = {
                        pool.submit(
                            self.evaluate_candidates,
                            query,
                            cands,
                            review_text=review_text,
                            offline_only=offline_only,
                        ): task_id
                        for task_id, query, cands, review_text in tasks
                    }
                    for fut in as_completed(fut_to_id):
                        task_id = fut_to_id[fut]
                        results[task_id] = fut.result()
        finally:
            self.cache.save()
        return results
