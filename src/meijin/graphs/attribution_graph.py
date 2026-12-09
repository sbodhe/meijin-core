"""Graph C: Deterministic CSV telemetry ingestion, signal scoring, and lift reporting."""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from meijin.models.telemetry import PostTelemetry, StructuralTags
from meijin.storage.db import Database

REQUIRED_CSV_COLUMNS = {
    "post_id",
    "published_at",
    "hook_pattern",
    "format",
    "content_pillar",
    "impressions",
    "saves",
    "substantive_comments",
    "profile_visits",
}


class GroupLiftRow(BaseModel):
    """Aggregated signal score and lift over baseline for a grouping bucket."""

    group_value: str
    post_count: int = Field(..., ge=1)
    avg_signal_score: float = Field(..., ge=0.0)
    lift_pct: float


class AttributionReport(BaseModel):
    """Summary of ingested CSV metrics and rolling lift tables."""

    ingested_count: int = Field(..., ge=0)
    total_records: int = Field(..., ge=0)
    baseline_signal_score: float = Field(..., ge=0.0)
    by_hook_pattern: list[GroupLiftRow] = Field(default_factory=list)
    by_content_pillar: list[GroupLiftRow] = Field(default_factory=list)


def compute_signal_score(
    *,
    impressions: int,
    saves: int,
    substantive_comments: int,
    profile_visits: int,
) -> float:
    """Compute signal_score: (saves*3 + substantive_comments*2 + visits) / max(impressions, 1)."""
    numerator = (saves * 3) + (substantive_comments * 2) + profile_visits
    return numerator / max(impressions, 1)


def _parse_bool(raw: str | None) -> bool:
    if raw is None:
        return False
    return raw.strip().lower() in {"1", "true", "yes", "y"}


def _parse_datetime(raw: str) -> datetime:
    cleaned = raw.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(cleaned)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def parse_metrics_csv(csv_path: Path | str) -> list[PostTelemetry]:
    """Parse a standard metrics CSV into validated PostTelemetry models."""
    target = Path(csv_path)
    if not target.exists():
        raise FileNotFoundError(f"Metrics CSV not found: {target}")

    records: list[PostTelemetry] = []
    with target.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"Metrics CSV has no header row: {target}")

        headers = {name.strip() for name in reader.fieldnames if name}
        missing = sorted(REQUIRED_CSV_COLUMNS - headers)
        if missing:
            raise ValueError(f"Metrics CSV missing required columns: {', '.join(missing)}")

        for row in reader:
            if not any((val or "").strip() for val in row.values()):
                continue
            impressions = int(row["impressions"])
            saves = int(row["saves"])
            substantive_comments = int(row["substantive_comments"])
            profile_visits = int(row["profile_visits"])
            signal_score = compute_signal_score(
                impressions=impressions,
                saves=saves,
                substantive_comments=substantive_comments,
                profile_visits=profile_visits,
            )
            tags = StructuralTags(
                hook_pattern=row["hook_pattern"].strip(),
                format=row["format"].strip(),
                content_pillar=row["content_pillar"].strip(),
                word_count=int(row["word_count"]) if row.get("word_count") else 0,
                has_code_or_diagram=_parse_bool(row.get("has_code_or_diagram")),
            )
            records.append(
                PostTelemetry(
                    post_id=row["post_id"].strip(),
                    published_at=_parse_datetime(row["published_at"]),
                    tags=tags,
                    impressions=impressions,
                    saves=saves,
                    substantive_comments=substantive_comments,
                    profile_visits=profile_visits,
                    signal_score=signal_score,
                )
            )
    return records


def _compute_group_lift(
    records: list[PostTelemetry],
    *,
    key_fn: str,
    baseline: float,
) -> list[GroupLiftRow]:
    buckets: dict[str, list[float]] = defaultdict(list)
    for rec in records:
        key = getattr(rec.tags, key_fn)
        buckets[key].append(rec.signal_score)

    rows: list[GroupLiftRow] = []
    for group_value, scores in buckets.items():
        avg_score = sum(scores) / len(scores)
        lift_pct = ((avg_score - baseline) / baseline * 100.0) if baseline > 0 else 0.0
        rows.append(
            GroupLiftRow(
                group_value=group_value,
                post_count=len(scores),
                avg_signal_score=avg_score,
                lift_pct=lift_pct,
            )
        )
    rows.sort(key=lambda item: (-item.avg_signal_score, item.group_value))
    return rows


def format_lift_table(report: AttributionReport) -> str:
    """Render rolling baseline lift tables grouped by hook_pattern and content_pillar."""
    lines = [
        f"Ingested: {report.ingested_count} row(s) | Total stored: {report.total_records} | "
        f"Baseline signal_score: {report.baseline_signal_score:.4f}",
        "",
        "### Lift by Hook Pattern",
        "| Hook Pattern | Posts | Avg Signal Score | Lift vs Baseline |",
        "|---|---:|---:|---:|",
    ]
    for row in report.by_hook_pattern:
        lines.append(
            f"| {row.group_value} | {row.post_count} | "
            f"{row.avg_signal_score:.4f} | {row.lift_pct:+.1f}% |"
        )

    lines.extend(
        [
            "",
            "### Lift by Content Pillar",
            "| Content Pillar | Posts | Avg Signal Score | Lift vs Baseline |",
            "|---|---:|---:|---:|",
        ]
    )
    for row in report.by_content_pillar:
        lines.append(
            f"| {row.group_value} | {row.post_count} | "
            f"{row.avg_signal_score:.4f} | {row.lift_pct:+.1f}% |"
        )
    return "\n".join(lines)


def run_attribution_graph(csv_path: Path | str, db: Database) -> AttributionReport:
    """Execute Graph C: parse CSV, upsert telemetry into SQLite, compute rolling lift."""
    parsed = parse_metrics_csv(csv_path)
    for record in parsed:
        db.upsert_telemetry(record)

    all_records = db.list_telemetry()
    baseline = (
        sum(rec.signal_score for rec in all_records) / len(all_records)
        if all_records
        else 0.0
    )

    by_hook = _compute_group_lift(all_records, key_fn="hook_pattern", baseline=baseline)
    by_pillar = _compute_group_lift(all_records, key_fn="content_pillar", baseline=baseline)

    return AttributionReport(
        ingested_count=len(parsed),
        total_records=len(all_records),
        baseline_signal_score=baseline,
        by_hook_pattern=by_hook,
        by_content_pillar=by_pillar,
    )
