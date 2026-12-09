"""Deterministic unit tests for Graph C attribution and rolling lift math."""

from __future__ import annotations

from pathlib import Path

import pytest

from meijin.graphs.attribution_graph import (
    compute_signal_score,
    format_lift_table,
    parse_metrics_csv,
    run_attribution_graph,
)
from meijin.storage.db import Database


def test_compute_signal_score_formula_and_zero_impressions_guard() -> None:
    # (10*3 + 5*2 + 20) / 1000 = 60 / 1000 = 0.06
    assert compute_signal_score(
        impressions=1000,
        saves=10,
        substantive_comments=5,
        profile_visits=20,
    ) == pytest.approx(0.06)

    # max(0, 1) prevents ZeroDivisionError
    assert compute_signal_score(
        impressions=0,
        saves=2,
        substantive_comments=1,
        profile_visits=1,
    ) == pytest.approx(9.0)


def test_attribution_graph_ingests_csv_and_computes_lift(tmp_path: Path) -> None:
    csv_file = tmp_path / "metrics.csv"
    csv_file.write_text(
        "post_id,published_at,hook_pattern,format,content_pillar,"
        "impressions,saves,substantive_comments,profile_visits\n"
        "p1,2026-04-01T10:00:00Z,contrarian_metric,short_post,architecture,1000,20,10,20\n"
        "p2,2026-04-05T10:00:00Z,contrarian_metric,long_post,architecture,1000,15,5,15\n"
        "p3,2026-04-10T10:00:00Z,story_opener,short_post,career,1000,5,5,5\n"
        "p4,2026-04-15T10:00:00Z,story_opener,short_post,career,1000,5,0,5\n",
        encoding="utf-8",
    )

    db = Database(tmp_path / "store.db")
    db.migrate()

    report = run_attribution_graph(csv_file, db)
    assert report.ingested_count == 4
    assert report.total_records == 4

    # Scores: p1=0.10, p2=0.07, p3=0.03, p4=0.02 -> baseline = 0.055
    assert report.baseline_signal_score == pytest.approx(0.055)

    hook_map = {row.group_value: row for row in report.by_hook_pattern}
    assert hook_map["contrarian_metric"].avg_signal_score == pytest.approx(0.085)
    expected_lift = (0.085 - 0.055) / 0.055 * 100.0
    assert hook_map["contrarian_metric"].lift_pct == pytest.approx(expected_lift)
    assert hook_map["story_opener"].avg_signal_score == pytest.approx(0.025)
    assert hook_map["story_opener"].lift_pct < 0

    pillar_map = {row.group_value: row for row in report.by_content_pillar}
    assert pillar_map["architecture"].post_count == 2
    assert pillar_map["career"].post_count == 2

    table = format_lift_table(report)
    assert "### Lift by Hook Pattern" in table
    assert "### Lift by Content Pillar" in table
    assert "contrarian_metric" in table
    assert "architecture" in table


def test_parse_metrics_csv_rejects_missing_columns(tmp_path: Path) -> None:
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("post_id,impressions\np1,500\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing required columns"):
        parse_metrics_csv(bad_csv)
