"""Unit tests for the deterministic voice linter and voice_contract.yaml."""

from __future__ import annotations

from pathlib import Path

import pytest

from meijin.linters.voice_linter import (
    default_voice_contract,
    lint_file,
    lint_text,
    load_voice_contract,
    write_default_voice_contract,
)

REPO_CONTRACT_PATH = Path(__file__).resolve().parents[1] / "voice_contract.yaml"


def test_repo_voice_contract_loads_and_matches_legacy_lexicon() -> None:
    contract = load_voice_contract(REPO_CONTRACT_PATH)
    expected_15 = {
        "leverage",
        "utilize",
        "harness",
        "facilitate",
        "landscape",
        "ecosystem",
        "synergy",
        "underpinnings",
        "robust",
        "comprehensive",
        "innovative",
        "dynamic",
        "effectively",
        "efficiently",
        "seamlessly",
    }
    assert set(contract.banned_phrases) == expected_15
    assert contract.avg_sentence_words == (10.0, 17.5)
    assert contract.max_paragraph_lines == 3
    assert contract.rubric_threshold == 0.8


def test_clean_draft_passes_with_zero_violations() -> None:
    contract = default_voice_contract()
    draft = (
        "Most teams ship agents before they measure failure rates in production.\n"
        "Between 2024–2026 we cut latency by 40–60% with deterministic checks.\n"
        "\n"
        "We replaced fuzzy prompt heuristics with strict SQLite schemas and regex rules.\n"
        "Our first-pass build reliability jumped once we stopped guessing with prompts."
    )
    violations = lint_text(draft, contract)
    assert violations == []


def test_em_dash_and_double_hyphen_flagged_while_numeric_en_dash_allowed() -> None:
    contract = default_voice_contract()
    draft = (
        "We tested local SQLite storage in 2024–2026 across 40–60% of our workloads.\n"
        "This sentence uses an em dash — which must be flagged immediately.\n"
        "This line uses a double hyphen -- which should also be flagged."
    )
    violations = lint_text(draft, contract)
    em_violations = [v for v in violations if v.rule_id == "no_em_dash"]
    assert [(v.line_number, v.matched_text) for v in em_violations] == [(2, "—"), (3, "--")]


def test_contrastive_pivot_patterns_detected() -> None:
    contract = default_voice_contract()
    draft = (
        "It's not about writing faster, it's about keeping your actual technical voice intact.\n"
        "This tool is not just a linter, but a strict compilation gate for drafts."
    )
    violations = lint_text(draft, contract)
    pivot_lines = [v.line_number for v in violations if v.rule_id == "no_contrastive_pivot"]
    assert pivot_lines == [1, 2]


def test_filler_opener_and_ai_signposting_detected() -> None:
    contract = default_voice_contract()
    draft = (
        "In today's market, teams publish generic content every week without real sources.\n"
        "Let's dive in to see how local storage avoids fragile remote dependencies.\n"
        "In conclusion, deterministic checks catch errors before any model runs."
    )
    violations = lint_text(draft, contract)
    rule_ids = {(v.line_number, v.rule_id) for v in violations}
    assert (1, "no_filler_opener") in rule_ids
    assert (2, "no_filler_opener") in rule_ids
    assert (3, "no_ai_signposting") in rule_ids


def test_nobody_trope_pattern_detected() -> None:
    contract = default_voice_contract()
    draft = (
        "There is a hidden tax nobody puts on the executive dashboard today.\n"
        "Teams keep shipping features nobody asked for while core workflows stall.\n"
    )
    violations = lint_text(draft, contract)
    nobody_lines = [v.line_number for v in violations if v.rule_id == "no_nobody_trope"]
    assert nobody_lines == [1, 2]


@pytest.mark.parametrize(
    "phrase",
    [
        "leverage",
        "UTILIZE",
        "Harness",
        "facilitate",
        "Landscape",
        "ecosystem",
        "SYNERGY",
        "underpinnings",
        "robust",
        "Comprehensive",
        "innovative",
        "dynamic",
        "effectively",
        "efficiently",
        "seamlessly",
    ],
)
def test_all_banned_phrases_case_insensitive(phrase: str) -> None:
    contract = default_voice_contract()
    draft = f"We built a local tool that tries to {phrase} our internal research notes cleanly."
    violations = lint_text(draft, contract)
    phrase_violations = [v for v in violations if v.rule_id == "banned_phrase"]
    assert len(phrase_violations) == 1
    assert phrase_violations[0].line_number == 1
    assert phrase_violations[0].matched_text.lower() == phrase.lower()


def test_banned_phrase_respects_word_boundaries() -> None:
    contract = default_voice_contract()
    draft = (
        "Our thermodynamics benchmark measured cold-start latency across twelve local runs today."
    )
    violations = lint_text(draft, contract)
    assert [v for v in violations if v.rule_id == "banned_phrase"] == []


def test_paragraph_line_limit_enforced() -> None:
    contract = default_voice_contract()
    draft = (
        "Line one explains why deterministic checks run before every model call.\n"
        "Line two explains why local SQLite keeps latency low during testing.\n"
        "Line three explains how exact quotes map back to source documents.\n"
        "Line four pushes this paragraph past the three line limit allowed."
    )
    violations = lint_text(draft, contract)
    para_violations = [v for v in violations if v.rule_id == "paragraph_length"]
    assert len(para_violations) == 1
    assert para_violations[0].line_number == 1


def test_sentence_cadence_too_short_and_too_long() -> None:
    contract = default_voice_contract()

    too_short = "Ship fast. Test early. Keep going."
    short_violations = [
        v for v in lint_text(too_short, contract) if v.rule_id == "sentence_cadence"
    ]
    assert len(short_violations) == 1

    too_long = (
        "When engineering teams combine unstructured notes with unvalidated prompts and skip "
        "deterministic verification across every stage of their publishing workflow they "
        "consistently ship bloated drafts that drift away from the original source evidence "
        "and dilute author credibility over time."
    )
    long_violations = [v for v in lint_text(too_long, contract) if v.rule_id == "sentence_cadence"]
    assert len(long_violations) == 1


def test_write_and_load_default_contract_and_lint_file(tmp_path: Path) -> None:
    contract_file = tmp_path / "voice_contract.yaml"
    assert write_default_voice_contract(contract_file) is True
    assert write_default_voice_contract(contract_file, force=False) is False
    assert write_default_voice_contract(contract_file, force=True) is True

    loaded = load_voice_contract(contract_file)
    draft_file = tmp_path / "draft.md"
    draft_file.write_text(
        "We should leverage local SQLite to store all project drafts safely.\n",
        encoding="utf-8",
    )
    violations = lint_file(draft_file, loaded)
    assert any(v.rule_id == "banned_phrase" for v in violations)


def test_lint_file_handles_cp1252_windows_encoding(tmp_path: Path) -> None:
    contract = default_voice_contract()
    cp1252_draft = tmp_path / "windows_draft.txt"
    cp1252_draft.write_bytes(
        "Most teams rely on em dashes — even when plain commas read cleaner.\n".encode("cp1252")
    )
    violations = lint_file(cp1252_draft, contract)
    assert any(v.rule_id == "no_em_dash" for v in violations)


def test_linter_ignores_embedded_markdown_cover_images() -> None:
    contract = default_voice_contract()
    draft = (
        "# When Output Is Cheap\n\n"
        "![Cover: landscape -- robust](/api/images/file/generated/part4_option_a_indigo.jpg)\n\n"
        "Teams doubled quarterly product launches, yet annual customer retention barely budged.\n\n"
        "Ask which concrete customer bottleneck actually shrank after that software "
        "release landed.\n"
    )
    assert lint_text(draft, contract) == []
