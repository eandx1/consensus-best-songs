"""Unit and HTTP API tests for the local personal listening tracker & Batch BTL ranker."""

from __future__ import annotations

import csv
import io
import json
import math
from pathlib import Path
import sys
import threading
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[3]
PERSONAL_DIR = REPO_ROOT / "personal"
TEST_DATA_2026 = REPO_ROOT / "python" / "tests" / "e2e" / "testdata" / "test_data_2026.json"

if str(PERSONAL_DIR) not in sys.path:
    sys.path.insert(0, str(PERSONAL_DIR))

import btl  # noqa: E402
import db  # noqa: E402
import server  # noqa: E402


def test_btl_order_independence_priors_and_uncertainty_shrinkage() -> None:
    """Batch BTL is strictly order-independent, respects bucket priors, and has no RD floor."""
    contenders = [
        btl.ContenderInput("s1", "soty", consensus_score=0.9),
        btl.ContenderInput("s2", "loved", consensus_score=0.7),
        btl.ContenderInput("s3", "liked", consensus_score=0.5),
        btl.ContenderInput("s4", "loved", consensus_score=0.4),
    ]

    # Cold start: ordered cleanly by bucket priors (`soty > loved > liked`)
    cold = btl.fit_btl_ranking(contenders, [])
    assert [it.song_id for it in cold.items] == ["s1", "s2", "s4", "s3"]

    # If `s2` (initially `loved`) beats `s1` (`soty`) repeatedly, it cleanly overtakes `s1`
    matches = [
        btl.ComparisonRecord(1, "s2", "s1", "a"),
        btl.ComparisonRecord(2, "s1", "s2", "b"),
        btl.ComparisonRecord(3, "s2", "s1", "a"),
        btl.ComparisonRecord(4, "s2", "s4", "a"),
        btl.ComparisonRecord(5, "s1", "s4", "a"),
        btl.ComparisonRecord(6, "s4", "s3", "a"),
    ]
    res_fwd = btl.fit_btl_ranking(contenders, matches)
    res_rev = btl.fit_btl_ranking(
        contenders,
        [
            btl.ComparisonRecord(idx + 1, m.song_a_id, m.song_b_id, m.outcome)
            for idx, m in enumerate(reversed(matches))
        ],
    )

    assert res_fwd.items[0].song_id == "s2"
    assert res_fwd.items[1].song_id == "s1"

    # Exact replay-order invariance (fixes Glicko-2 single-match decay bug)
    for sid in ("s1", "s2", "s3", "s4"):
        assert math.isclose(
            res_fwd.theta_by_id[sid], res_rev.theta_by_id[sid], rel_tol=1e-10, abs_tol=1e-10
        )

    # Standard error shrinks continuously toward 0 across a connected pool (no ~59.6 Elo floor)
    pairs = [("s1", "s2"), ("s1", "s3"), ("s1", "s4"), ("s2", "s4"), ("s4", "s3")]
    many_matches = [
        btl.ComparisonRecord(
            k + 1,
            pairs[k % len(pairs)][0],
            pairs[k % len(pairs)][1],
            "a" if (k // len(pairs)) % 3 != 0 else "b",
        )
        for k in range(250)
    ]
    res_many = btl.fit_btl_ranking(contenders, many_matches)
    s1_se = next(it.std_err for it in res_many.items if it.song_id == "s1")
    assert s1_se < 0.25  # < 44 Elo points (well below Glicko-2's ~59.6 wall)


def test_btl_ties_skips_pins_and_pair_selector_no_cycle_trap() -> None:
    """Skips do not alter ratings and prevent re-serving; pins lock exact slots; cycles don't trap."""
    contenders = [
        btl.ContenderInput("a", "soty"),
        btl.ContenderInput("b", "soty"),
        btl.ContenderInput("c", "soty"),
        btl.ContenderInput("d", "loved", pinned_rank=1),
    ]

    base = btl.fit_btl_ranking(contenders, [])
    with_skip = btl.fit_btl_ranking(
        contenders, [btl.ComparisonRecord(1, "a", "b", "skip")]
    )
    assert with_skip.skipped_comparisons_count == 1
    for sid in ("a", "b", "c", "d"):
        assert math.isclose(base.theta_by_id[sid], with_skip.theta_by_id[sid], abs_tol=1e-12)

    # Pinned rank locks `d` into #1 even though `a, b, c` have higher `soty` priors
    assert with_skip.items[0].song_id == "d"
    assert with_skip.items[0].rank == 1

    # Skipped pair `(a, b)` is excluded from immediate pair selection
    picked = btl.select_next_pair(
        with_skip, [btl.ComparisonRecord(1, "a", "b", "skip")], target=10, seed=7
    )
    assert picked is not None
    assert {picked[0], picked[1]} != {"a", "b"}

    # Even with an explicit A > B > C > A cycle + flip, pair selector never gets stuck on 1 pair
    cycle_history = [
        btl.ComparisonRecord(1, "a", "b", "a"),
        btl.ComparisonRecord(2, "b", "c", "a"),
        btl.ComparisonRecord(3, "c", "a", "a"),
        btl.ComparisonRecord(4, "a", "b", "b"),  # 2-cycle between a and b
    ]
    fit_cyc = btl.fit_btl_ranking(contenders, cycle_history)
    nxt = btl.select_next_pair(fit_cyc, cycle_history, target=10, max_pair_repeats=2, seed=11)
    assert nxt is not None
    assert {nxt[0], nxt[1]} != {"a", "b"}


def test_personal_store_fallback_id_healing_and_exports(tmp_path: Path) -> None:
    """Upgrading a fallback ID to an ISRC in `data.json` heals `tracks` and `comparisons`."""
    data_copy = tmp_path / "data.json"
    raw = json.loads(TEST_DATA_2026.read_text(encoding="utf-8"))
    data_copy.write_text(json.dumps(raw), encoding="utf-8")

    db_file = tmp_path / "2026.sqlite"
    store = db.PersonalStore(year=2026, data_json_path=data_copy, db_path=db_file)

    # Triage fallback song + 2 ISRC songs and record a comparison referencing the fallback ID
    store.update_track(
        "fallback:static_youth:ghost",
        bucket="soty",
        revisit=True,
        start_sec=52,
        notes="Massive fuzz chorus",
    )
    store.update_track("USRC12600001", bucket="soty", notes="Synth anthem")
    store.update_track("USRC12600002", bucket="loved")
    store.record_comparison("fallback:static_youth:ghost", "USRC12600001", "a")

    # Simulate Stage 2/3 upgrading `fallback:static_youth:ghost` -> canonical ISRC `USRC12699999`
    for s in raw["songs"]:
        if s["id"] == "fallback:static_youth:ghost":
            s["id"] = "USRC12699999"
    data_copy.write_text(json.dumps(raw), encoding="utf-8")

    reload_info = store.reload_data_json()
    assert reload_info["healed_ids"] == [
        {"old_id": "fallback:static_youth:ghost", "new_id": "USRC12699999"}
    ]

    rankings = store.get_rankings_view()
    assert rankings["contender_count"] == 3
    top_item = rankings["items"][0]
    assert top_item["id"] == "USRC12699999"
    assert top_item["notes"] == "Massive fuzz chorus"
    assert top_item["start_sec"] == 52
    assert top_item["wins"] == 1

    # Verify CSV, Markdown, and JSON backup round-trip
    csv_out = store.export_csv()
    rows = list(csv.DictReader(io.StringIO(csv_out)))
    assert len(rows) == 3
    assert rows[0]["isrc"] == "USRC12699999"
    assert rows[0]["personal_bucket"] == "soty"
    assert rows[0]["personal_notes"] == "Massive fuzz chorus"

    md_out = store.export_markdown()
    assert "1. **Static Youth**" in md_out
    assert "Massive fuzz chorus" in md_out

    backup = store.export_backup_json(save_snapshot=True)
    assert Path(backup["saved_backup_path"]).is_file()

    restored_store = db.PersonalStore(
        year=2026, data_json_path=data_copy, db_path=tmp_path / "restored.sqlite"
    )
    summary = restored_store.import_backup_json(backup)
    assert summary["tracks_upserted"] == 3
    assert summary["comparisons_imported"] == 1
    assert restored_store.get_rankings_view()["items"][0]["id"] == "USRC12699999"

