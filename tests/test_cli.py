"""Unit tests for the Typer CLI commands."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from meijin.cli import app
from meijin.llm.client import LLMClient
from meijin.storage.db import Database

runner = CliRunner()


def test_cli_init_creates_db_and_contract(tmp_path: Path) -> None:
    db_path = tmp_path / ".meijin" / "store.db"
    contract_path = tmp_path / "voice_contract.yaml"

    result = runner.invoke(
        app,
        ["init", "--db-path", str(db_path), "--contract", str(contract_path)],
    )
    assert result.exit_code == 0
    assert db_path.exists()
    assert contract_path.exists()
    assert "Wrote default voice contract" in result.stdout

    # Second run without --force preserves existing contract
    second = runner.invoke(
        app,
        ["init", "--db-path", str(db_path), "--contract", str(contract_path)],
    )
    assert second.exit_code == 0
    assert "already exists" in second.stdout


def test_cli_lint_passes_on_clean_draft_and_fails_on_violations(tmp_path: Path) -> None:
    contract_path = tmp_path / "voice_contract.yaml"
    runner.invoke(
        app,
        ["init", "--db-path", str(tmp_path / "store.db"), "--contract", str(contract_path)],
    )

    clean_draft = tmp_path / "clean.md"
    clean_draft.write_text(
        "Most engineering teams skip deterministic linting and rely on slow prompt loops.\n"
        "Running local regex rules catches drift in milliseconds without spending tokens.\n",
        encoding="utf-8",
    )
    clean_result = runner.invoke(
        app,
        ["lint", str(clean_draft), "--contract", str(contract_path)],
    )
    assert clean_result.exit_code == 0
    assert "0 voice violations" in clean_result.stdout

    bad_draft = tmp_path / "bad.md"
    bad_draft.write_text(
        "In today's world, teams leverage robust tools — seamlessly improving output.\n",
        encoding="utf-8",
    )
    bad_result = runner.invoke(
        app,
        ["lint", str(bad_draft), "--contract", str(contract_path)],
    )
    assert bad_result.exit_code == 1
    assert "no_em_dash" in bad_result.stdout
    assert "banned_phrase" in bad_result.stdout
    assert "no_filler_opener" in bad_result.stdout


def test_cli_compile_checkpoints_and_writes_artifact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / ".meijin" / "store.db"
    contract_path = tmp_path / "voice_contract.yaml"
    drafts_dir = tmp_path / ".meijin" / "drafts"
    source_path = tmp_path / "note.md"
    source_path.write_text(
        "Our local SQLite vector index reduced p95 latency from 210ms to 19ms.\n",
        encoding="utf-8",
    )

    runner.invoke(app, ["init", "--db-path", str(db_path), "--contract", str(contract_path)])

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        system = kwargs["messages"][0]["content"].lower()
        if "extract verifiable atomic claims" in system:
            payload: dict[str, Any] = {
                "claims": [
                    {
                        "id": "clm-1",
                        "source_id": "src-test",
                        "claim_text": "Local SQLite vector index reduced p95 latency to 19ms.",
                        "exact_quote": "reduced p95 latency from 210ms to 19ms",
                        "char_offset": 0,
                        "confidence": 0.99,
                    }
                ]
            }
        elif "drafting publishable content" in system:
            payload = {
                "draft_text": (
                    "Moving our vector index into local SQLite cut p95 latency from 210ms "
                    "down to 19ms.\n"
                    "We removed remote network hops without adding any extra container services.\n"
                ),
                "citations": [{"claim_id": "clm-1", "excerpt": "210ms down to 19ms"}],
            }
        elif "voice rubric critic" in system:
            payload = {"score": 0.9, "feedback": []}
        else:
            payload = {"passed": True, "cited_claim_ids": ["clm-1"], "ungrounded_claims": []}
        return {
            "choices": [{"message": {"content": json.dumps(payload)}}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 25, "total_tokens": 75},
            "cost_usd": 0.001,
        }

    monkeypatch.setattr(
        "meijin.cli.LLMClient",
        lambda **kwargs: LLMClient(completion_fn=fake_completion, **kwargs),
    )

    result = runner.invoke(
        app,
        [
            "compile",
            str(source_path),
            "--format",
            "short_post",
            "--contract",
            str(contract_path),
            "--db-path",
            str(db_path),
            "--drafts-dir",
            str(drafts_dir),
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert "(passed)" in result.stdout

    db = Database(db_path)
    runs = db.list_draft_runs()
    assert len(runs) == 1
    assert (drafts_dir / f"{runs[0]['run_id']}.md").exists()

    invalid = runner.invoke(
        app,
        ["compile", str(source_path), "--format", "invalid_fmt", "--contract", str(contract_path)],
    )
    assert invalid.exit_code == 2


def test_cli_publish_and_sync_metrics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / ".meijin" / "store.db"
    db = Database(db_path)
    db.migrate()
    db.save_draft_run(
        run_id="run-pub-1",
        source_hash="hash-pub",
        status="passed",
        draft_text="Local SQLite replaces fragile container stacks for single-user AI tools.",
        citations=[],
    )

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        payload = {
            "stances": [
                {
                    "topic_cluster": "local-storage",
                    "position_summary": "Local SQLite replaces container stacks.",
                }
            ]
        }
        return {
            "choices": [{"message": {"content": json.dumps(payload)}}],
            "usage": {"prompt_tokens": 30, "completion_tokens": 20, "total_tokens": 50},
            "cost_usd": 0.0002,
        }

    async def fake_embedding(**kwargs: Any) -> dict[str, Any]:
        return {
            "data": [{"embedding": [1.0, 0.0, 0.0]}],
            "usage": {"prompt_tokens": 10, "total_tokens": 10},
            "cost_usd": 0.0001,
        }

    monkeypatch.setattr(
        "meijin.cli.LLMClient",
        lambda **kwargs: LLMClient(
            completion_fn=fake_completion,
            embedding_fn=fake_embedding,
            **kwargs,
        ),
    )

    pub_res = runner.invoke(app, ["publish", "run-pub-1", "--db-path", str(db_path)])
    assert pub_res.exit_code == 0, pub_res.stdout
    assert "Published run-pub-1" in pub_res.stdout
    assert "stances=1" in pub_res.stdout

    csv_path = tmp_path / "metrics.csv"
    csv_path.write_text(
        "post_id,published_at,hook_pattern,format,content_pillar,"
        "impressions,saves,substantive_comments,profile_visits\n"
        "p1,2026-04-01T10:00:00Z,metric_lead,short_post,engineering,1000,10,5,10\n",
        encoding="utf-8",
    )
    sync_res = runner.invoke(app, ["sync-metrics", str(csv_path), "--db-path", str(db_path)])
    assert sync_res.exit_code == 0, sync_res.stdout
    assert "Lift by Hook Pattern" in sync_res.stdout
    assert "metric_lead" in sync_res.stdout


def test_cli_polish_and_image_commands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    contract_path = tmp_path / "voice_contract.yaml"
    runner.invoke(
        app,
        ["init", "--db-path", str(tmp_path / "store.db"), "--contract", str(contract_path)],
    )
    draft_path = tmp_path / "article.md"
    draft_path.write_text(
        "# When Output Is Cheap\n\n"
        "Teams doubled quarterly launches after adopting AI tools across product teams.\n\n"
        "When output becomes cheap, our old proxies for impact stop working.\n\n"
        "## What Counts Next\n\n"
        "Impact starts where generation ends and real customer workflows improve.\n",
        encoding="utf-8",
    )
    polished_out = tmp_path / "article_polished.md"
    pol_res = runner.invoke(
        app,
        [
            "polish",
            str(draft_path),
            "--contract",
            str(contract_path),
            "--output",
            str(polished_out),
            "--deterministic",
        ],
    )
    assert pol_res.exit_code == 0, pol_res.stdout
    assert polished_out.exists()
    assert "violations=0" in pol_res.stdout

    refs_dir = tmp_path / "refs"
    refs_dir.mkdir()
    (refs_dir / "part3-cover.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 24)
    img_out = tmp_path / "cover.png"

    async def fake_image_fn(**kwargs: Any) -> tuple[bytes, str]:
        return b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "image/png"

    monkeypatch.setattr(
        "meijin.cli.LLMClient",
        lambda **kwargs: LLMClient(image_fn=fake_image_fn, **kwargs),
    )

    img_res = runner.invoke(
        app,
        [
            "image",
            str(draft_path),
            "--refs",
            str(refs_dir),
            "--output",
            str(img_out),
            "--series",
            "THE 42 PROBLEM / PART 4",
        ],
    )
    assert img_res.exit_code == 0, img_res.stdout
    assert img_out.exists()
    assert "refs=1" in img_res.stdout
