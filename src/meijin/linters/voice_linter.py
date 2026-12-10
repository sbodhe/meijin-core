"""Pure Python deterministic voice linter enforcing VoiceContract rules."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from meijin.models.voice import BannedPattern, LintViolation, VoiceContract

DEFAULT_CONTRACT_PATH = Path("voice_contract.yaml")

_WORD_RE = re.compile(r"\b[\w'-]+\b")
_SENTENCE_SPLIT_RE = re.compile(r"[.!?]+(?:\s+|$)")
_CODE_FENCE_RE = re.compile(r"```.*?```", flags=re.DOTALL)
_IMAGE_LINE_RE = re.compile(r"^!\[[^\]]*\]\([^)]+\)\s*$")


def default_voice_contract() -> VoiceContract:
    """Return the default VoiceContract derived from docs/legacy_spec.md."""
    return VoiceContract(
        version="0.1",
        avg_sentence_words=(10.0, 17.5),
        max_paragraph_lines=3,
        banned_patterns=[
            BannedPattern(
                id="no_em_dash",
                pattern=r"(?:\u2014|--)",
                message="Em dashes are banned; use a period or comma instead.",
            ),
            BannedPattern(
                id="no_contrastive_pivot",
                pattern=(
                    r"\b(?:it['’]s not|it is not|it isn['’]t|this isn['’]t|that['’]s not)\b"
                    r"[^.!?\n]{1,70}[,;]\s*(?:it['’]s|it is|this is|that['’]s)\b"
                    r"|\bnot (?:just|merely|only)\b[^.!?\n]{1,60},\s*but\b"
                ),
                message="Avoid contrastive pivot constructions that delay the point.",
            ),
            BannedPattern(
                id="no_filler_opener",
                pattern=(
                    r"^\s*(?:in today['’]s\b|let['’]s dive in\b|here['’]s the thing\b"
                    r"|let['’]s unpack\b|in the ever-evolving\b|in a world where\b)"
                ),
                message="Avoid filler openers and hollow throat-clearing.",
            ),
            BannedPattern(
                id="no_ai_signposting",
                pattern=r"\b(?:in conclusion|to summarize|in summary|as an ai)\b",
                message="Avoid AI signposting and assistant meta-commentary.",
            ),
            BannedPattern(
                id="no_nobody_trope",
                pattern=(
                    r"\bnobody (?:puts|talks about|asked for|is talking about"
                    r"|tells you|mentions|wants to admit)\b"
                ),
                message=(
                    "Avoid AI-cliche 'nobody ...' framing "
                    "(e.g., 'nobody talks about', 'nobody asked for')."
                ),
            ),
        ],
        banned_phrases=[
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
        ],
        structural_rules=[
            (
                "Write in first person from lived engineering and leadership experience, "
                "not as an AI assistant."
            ),
            "Ground every factual claim in source passages; never invent facts or metrics.",
            "Anchor every output around the stated key takeaway without drifting.",
            (
                "Target ~14 words/sentence by pairing crisp short assertions with "
                "concise analytical sentences."
            ),
            (
                "Use sharp, earned rhetorical questions sparingly (~1 per 15 sentences) "
                "to challenge assumptions."
            ),
            "Avoid rule-of-three padding and synonym cycling across technical terms.",
            "Cut setup-only sentences that carry no concrete payload.",
            "Do not add disclaimers, meta-commentary, or corporate signaling language.",
            "Omit hashtags on LinkedIn short posts and Substack Notes.",
        ],
        rubric_threshold=0.8,
    )


def write_default_voice_contract(
    path: Path | str = DEFAULT_CONTRACT_PATH,
    *,
    force: bool = False,
) -> bool:
    """Write the default voice contract YAML to disk. Returns True if written."""
    target = Path(path)
    if target.exists() and not force:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    contract = default_voice_contract()
    data = contract.model_dump(mode="json")
    data["avg_sentence_words"] = list(contract.avg_sentence_words)
    yaml_text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    target.write_text(yaml_text, encoding="utf-8")
    return True


def load_voice_contract(path: Path | str = DEFAULT_CONTRACT_PATH) -> VoiceContract:
    """Load and validate a VoiceContract from a YAML file."""
    target = Path(path)
    raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Voice contract at {target} must be a YAML mapping.")
    return VoiceContract.model_validate(raw)


def _extract_sentences(text: str) -> list[str]:
    """Split prose text into non-empty sentences, excluding code blocks, headings, and breaks."""
    cleaned = _CODE_FENCE_RE.sub("", text)
    paragraphs = re.split(r"\r?\n\s*\r?\n", cleaned)
    sentences: list[str] = []
    for paragraph in paragraphs:
        prose_lines = [
            line.strip()
            for line in paragraph.splitlines()
            if line.strip()
            and not re.match(r"^#{1,6}\s+", line.strip())
            and not re.match(r"^(?:[-*_]\s*){3,}$", line.strip())
            and not _IMAGE_LINE_RE.match(line.strip())
        ]
        joined = " ".join(prose_lines)
        if not joined:
            continue
        for chunk in _SENTENCE_SPLIT_RE.split(joined):
            stripped = chunk.strip()
            if stripped and _WORD_RE.search(stripped):
                sentences.append(stripped)
    return sentences


def _check_sentence_cadence(text: str, contract: VoiceContract) -> list[LintViolation]:
    sentences = _extract_sentences(text)
    if not sentences:
        return []

    total_words = sum(len(_WORD_RE.findall(sentence)) for sentence in sentences)
    avg_words = total_words / len(sentences)
    min_words, max_words = contract.avg_sentence_words
    if avg_words < min_words or avg_words > max_words:
        return [
            LintViolation(
                line_number=1,
                rule_id="sentence_cadence",
                matched_text=f"avg={avg_words:.1f} words/sentence",
                message=(
                    f"Average sentence length ({avg_words:.1f} words) is outside "
                    f"contract range [{min_words:g}, {max_words:g}]."
                ),
            )
        ]
    return []


def _check_paragraph_lines(lines: list[str], contract: VoiceContract) -> list[LintViolation]:
    violations: list[LintViolation] = []
    paragraph_start: int | None = None
    paragraph_lines: list[str] = []

    def _flush() -> None:
        if paragraph_start is not None and len(paragraph_lines) > contract.max_paragraph_lines:
            violations.append(
                LintViolation(
                    line_number=paragraph_start,
                    rule_id="paragraph_length",
                    matched_text=paragraph_lines[0].strip(),
                    message=(
                        f"Paragraph has {len(paragraph_lines)} lines "
                        f"(max allowed: {contract.max_paragraph_lines})."
                    ),
                )
            )

    for idx, line in enumerate(lines, start=1):
        if line.strip():
            if paragraph_start is None:
                paragraph_start = idx
            paragraph_lines.append(line)
        else:
            _flush()
            paragraph_start = None
            paragraph_lines = []
    _flush()

    return violations


def _check_banned_patterns(lines: list[str], contract: VoiceContract) -> list[LintViolation]:
    violations: list[LintViolation] = []
    compiled = [
        (bp, re.compile(bp.pattern, flags=re.IGNORECASE)) for bp in contract.banned_patterns
    ]
    for line_no, line in enumerate(lines, start=1):
        if _IMAGE_LINE_RE.match(line.strip()):
            continue
        for bp, regex in compiled:
            for match in regex.finditer(line):
                violations.append(
                    LintViolation(
                        line_number=line_no,
                        rule_id=bp.id,
                        matched_text=match.group(0),
                        message=bp.message,
                    )
                )
    return violations


def _check_banned_phrases(lines: list[str], contract: VoiceContract) -> list[LintViolation]:
    violations: list[LintViolation] = []
    compiled = [
        (
            phrase,
            re.compile(rf"(?<!\w){re.escape(phrase)}(?!\w)", flags=re.IGNORECASE),
        )
        for phrase in contract.banned_phrases
    ]
    for line_no, line in enumerate(lines, start=1):
        if _IMAGE_LINE_RE.match(line.strip()):
            continue
        for phrase, regex in compiled:
            for match in regex.finditer(line):
                violations.append(
                    LintViolation(
                        line_number=line_no,
                        rule_id="banned_phrase",
                        matched_text=match.group(0),
                        message=f"Banned phrase '{phrase}' detected.",
                    )
                )
    return violations


def lint_text(text: str, contract: VoiceContract) -> list[LintViolation]:
    """Run all deterministic VoiceContract checks against draft text (0 LLM calls)."""
    lines = text.splitlines()
    violations: list[LintViolation] = []
    violations.extend(_check_sentence_cadence(text, contract))
    violations.extend(_check_paragraph_lines(lines, contract))
    violations.extend(_check_banned_patterns(lines, contract))
    violations.extend(_check_banned_phrases(lines, contract))
    violations.sort(key=lambda item: (item.line_number, item.rule_id, item.matched_text))
    return violations


def lint_file(draft_path: Path | str, contract: VoiceContract) -> list[LintViolation]:
    """Read a draft file (UTF-8 with CP1252 fallback) and run deterministic voice linting."""
    raw_bytes = Path(draft_path).read_bytes()
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw_bytes.decode("cp1252")
    return lint_text(text, contract)
