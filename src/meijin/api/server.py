"""Local-first FastAPI server bridging Meijin Studio UI to meijin-core."""

from __future__ import annotations

import hashlib
import re
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import yaml
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from meijin.editor.community_blurb import (
    InspirationPiece,
    build_community_blurb_deterministic,
    build_community_blurb_llm,
)
from meijin.editor.formatter import polish_article_deterministic, polish_article_llm
from meijin.editor.reviser import InlineComment, revise_draft_with_comments
from meijin.graphs.attribution_graph import _compute_group_lift
from meijin.graphs.compile_graph import (
    DEFAULT_DRAFTS_DIR,
    TargetFormat,
    run_compile_graph,
)
from meijin.graphs.stance_graph import DEFAULT_CONFLICT_SIMILARITY, run_stance_graph
from meijin.ingest.parser import parse_source_file
from meijin.ingest.rss import FetchBytesFn, attach_stance_matches, fetch_feed_articles
from meijin.linters.voice_linter import (
    DEFAULT_CONTRACT_PATH,
    _extract_sentences,
    lint_text,
    load_voice_contract,
    write_default_voice_contract,
)
from meijin.llm.client import LLMClient
from meijin.media.image_gen import (
    COVER_PALETTES,
    DEFAULT_IMAGES_DIR,
    DEFAULT_REFS_DIR,
    SCENE_ARCHETYPES,
    ArchetypeName,
    PaletteName,
    default_eyebrow,
    generate_article_image,
)
from meijin.storage.db import DEFAULT_DB_PATH, Database

_WORD_RE = re.compile(r"\b[\w'-]+\b")
_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class LintRequest(BaseModel):
    text: str


class PolishRequest(BaseModel):
    text: str
    mode: Literal["deterministic", "llm"] = "deterministic"


class ReviseRequest(BaseModel):
    text: str
    comments: list[InlineComment] = Field(..., min_length=1)


class BanPhraseRequest(BaseModel):
    phrase: str = Field(..., min_length=1)


class IdeaCreateRequest(BaseModel):
    title: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)
    source_kind: str = "note"
    status: str = "inbox"
    tags: list[str] = Field(default_factory=list)


class IdeaUpdateRequest(BaseModel):
    title: str | None = None
    content: str | None = None
    status: str | None = None
    tags: list[str] | None = None


class DraftSaveRequest(BaseModel):
    content: str


class DraftPublishRequest(BaseModel):
    content: str | None = None
    similarity_threshold: float = Field(default=DEFAULT_CONFLICT_SIMILARITY, ge=0.0, le=1.0)


class DraftCompileRequest(BaseModel):
    content: str | None = None
    target_format: TargetFormat = "long_post"
    save_as_new_file: bool = False


class ImageGenerateRequest(BaseModel):
    draft_filename: str | None = None
    draft_text: str | None = None
    eyebrow: str | None = None
    series_label: str = ""
    metaphor_notes: str = ""
    palette: PaletteName = "auto"
    archetype: ArchetypeName = "auto"
    aspect_ratio: str = "3:2"


class FeedCreateRequest(BaseModel):
    title: str = Field(..., min_length=1)
    url: str = Field(..., min_length=8)


class HarvestRequest(BaseModel):
    title: str = Field(..., min_length=1)
    quote: str = Field(..., min_length=1)
    source_url: str = ""
    angle_note: str = ""
    tags: list[str] = Field(default_factory=list)


class CommunityCreateRequest(BaseModel):
    name: str = Field(..., min_length=1)
    platform: str = "Substack Chat"
    url: str = ""
    ritual_name: str = ""
    cadence_day: str = "Anytime"
    traffic_tier: Literal["high", "medium", "emerging"] = "high"
    inspiration_focus: Literal["auto", "women_in_tech", "applied_ai", "all"] = "auto"
    notes: str = ""


class CommunityLogShareRequest(BaseModel):
    post_title: str = Field(..., min_length=1)
    note: str = ""


class RelationshipCreateRequest(BaseModel):
    name: str = Field(..., min_length=1)
    publication: str = ""
    url: str = ""
    community_id: str | None = None
    topics: str = ""
    status: Literal["warming", "peer", "collaborator", "recommended"] = "warming"
    notes: str = ""


class RelationshipEngageRequest(BaseModel):
    kind: Literal["commented", "recommended", "shoutout", "collaborated"] = "commented"
    summary: str = Field(..., min_length=1)


class CommunityBlurbRequest(BaseModel):
    community_id: str = Field(..., min_length=1)
    draft_filename: str = Field(..., min_length=1)
    post_url: str = ""
    angle_hint: str = ""
    author_bio: str | None = None
    include_inspiration: bool = True
    inspiration_focus: Literal["auto", "women_in_tech", "applied_ai", "all"] | None = None
    inspiration: InspirationPiece | None = None
    mode: Literal["deterministic", "llm"] = "deterministic"


class AuthorBioRequest(BaseModel):
    author_bio: str = ""


def _validate_filename(filename: str) -> str:
    if not _SAFE_FILENAME_RE.match(filename) or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    return filename


def _read_text_safe(path: Path) -> str:
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def _cadence_stats(text: str) -> tuple[int, int, float]:
    sentences = _extract_sentences(text)
    words = sum(len(_WORD_RE.findall(s)) for s in sentences)
    avg = round(words / len(sentences), 1) if sentences else 0.0
    return words, len(sentences), avg


def create_app(
    *,
    db_path: Path | str = DEFAULT_DB_PATH,
    contract_path: Path | str = DEFAULT_CONTRACT_PATH,
    drafts_dir: Path | str = DEFAULT_DRAFTS_DIR,
    images_dir: Path | str = DEFAULT_IMAGES_DIR,
    refs_dir: Path | str = DEFAULT_REFS_DIR,
    studio_dist_dir: Path | str = Path("studio/dist"),
    llm_client_factory: Callable[[], LLMClient] = LLMClient,
    feed_fetch_fn: FetchBytesFn | None = None,
) -> FastAPI:
    """Create the local FastAPI bridge for Meijin Studio."""
    db = Database(db_path)
    db.migrate()
    contract_file = Path(contract_path)
    if not contract_file.exists():
        write_default_voice_contract(contract_file)

    drafts_root = Path(drafts_dir)
    images_root = Path(images_dir)
    refs_root = Path(refs_dir)
    drafts_root.mkdir(parents=True, exist_ok=True)
    images_root.mkdir(parents=True, exist_ok=True)

    app = FastAPI(title="Meijin Studio API", version="0.3.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8420",
            "http://127.0.0.1:8420",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/overview")
    def get_overview() -> dict[str, Any]:
        active_stances = db.list_stances(status="active")
        evolved_stances = db.list_stances(status="evolved")
        edges = db.list_stance_edges()
        telemetry = db.list_telemetry()
        ideas = db.list_ideas()
        draft_files = sorted(drafts_root.glob("*.md"))
        ref_files = [
            p
            for p in (refs_root.iterdir() if refs_root.exists() else [])
            if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        ]
        gen_files = [
            p
            for p in images_root.iterdir()
            if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        ]
        return {
            "ideas_count": len(ideas),
            "feeds_count": len(db.list_feeds()),
            "drafts_count": len(draft_files),
            "active_stances": len(active_stances),
            "evolved_stances": len(evolved_stances),
            "stance_edges": len(edges),
            "telemetry_count": len(telemetry),
            "reference_images": len(ref_files),
            "generated_images": len(gen_files),
            "default_eyebrow": default_eyebrow(),
        }

    # ------------------------------------------------------------------
    # Voice Contract & Instant Deterministic Linter
    # ------------------------------------------------------------------
    @app.get("/api/contract")
    def get_contract() -> dict[str, Any]:
        return load_voice_contract(contract_file).model_dump(mode="json")

    @app.post("/api/contract/ban-phrase")
    def ban_phrase(req: BanPhraseRequest) -> dict[str, Any]:
        phrase = req.phrase.strip().lower()
        if not phrase:
            raise HTTPException(status_code=400, detail="Phrase cannot be empty.")
        contract = load_voice_contract(contract_file)
        if phrase not in {p.lower() for p in contract.banned_phrases}:
            data = contract.model_dump(mode="json")
            data["avg_sentence_words"] = list(contract.avg_sentence_words)
            data["banned_phrases"].append(phrase)
            contract_file.write_text(
                yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
                encoding="utf-8",
            )
            contract = load_voice_contract(contract_file)
        return contract.model_dump(mode="json")

    @app.post("/api/lint")
    def lint_draft_api(req: LintRequest) -> dict[str, Any]:
        contract = load_voice_contract(contract_file)
        violations = lint_text(req.text, contract)
        words, sentence_count, avg_words = _cadence_stats(req.text)
        return {
            "violations": [v.model_dump(mode="json") for v in violations],
            "word_count": words,
            "sentence_count": sentence_count,
            "avg_sentence_words": avg_words,
            "target_bounds": list(contract.avg_sentence_words),
            "max_paragraph_lines": contract.max_paragraph_lines,
        }

    @app.post("/api/polish")
    async def polish_draft_api(req: PolishRequest) -> dict[str, Any]:
        contract = load_voice_contract(contract_file)
        if req.mode == "llm":
            result = await polish_article_llm(req.text, contract, llm_client_factory())
        else:
            result = polish_article_deterministic(req.text, contract)
        return result.model_dump(mode="json")

    @app.post("/api/revise")
    async def revise_draft_api(req: ReviseRequest) -> dict[str, Any]:
        contract = load_voice_contract(contract_file)
        try:
            result = await revise_draft_with_comments(
                draft_text=req.text,
                comments=req.comments,
                contract=contract,
                llm_client=llm_client_factory(),
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return result.model_dump(mode="json")

    # ------------------------------------------------------------------
    # Capture Inbox & Voice-Note Transcription
    # ------------------------------------------------------------------
    @app.get("/api/ideas")
    def list_ideas_api(status: str | None = Query(default=None)) -> list[dict[str, Any]]:
        return db.list_ideas(status=status)

    @app.post("/api/ideas")
    def create_idea_api(req: IdeaCreateRequest) -> dict[str, Any]:
        idea_id = f"idea-{uuid.uuid4().hex[:10]}"
        return db.save_idea(
            idea_id=idea_id,
            title=req.title.strip(),
            content=req.content.strip(),
            source_kind=req.source_kind,
            status=req.status,
            tags=req.tags,
        )

    @app.patch("/api/ideas/{idea_id}")
    def update_idea_api(idea_id: str, req: IdeaUpdateRequest) -> dict[str, Any]:
        existing = db.get_idea(idea_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Idea not found.")
        return db.save_idea(
            idea_id=idea_id,
            title=req.title if req.title is not None else existing["title"],
            content=req.content if req.content is not None else existing["content"],
            source_kind=existing["source_kind"],
            status=req.status if req.status is not None else existing["status"],
            tags=req.tags if req.tags is not None else existing["tags"],
            created_at=existing["created_at"],
        )

    @app.delete("/api/ideas/{idea_id}")
    def delete_idea_api(idea_id: str) -> dict[str, bool]:
        if not db.delete_idea(idea_id):
            raise HTTPException(status_code=404, detail="Idea not found.")
        return {"deleted": True}

    @app.post("/api/ideas/transcribe")
    async def transcribe_voice_note(
        audio: UploadFile = File(...),  # noqa: B008
        title: str = Query(default="Voice Note"),
    ) -> dict[str, Any]:
        audio_bytes = await audio.read()
        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Empty audio upload.")
        mime = audio.content_type or "audio/webm"
        client = llm_client_factory()
        try:
            transcript = await client.transcribe_audio(audio_bytes=audio_bytes, mime_type=mime)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        first_line = transcript.splitlines()[0].strip()[:72]
        idea_title = title if title != "Voice Note" else (first_line or "Voice Note")
        return db.save_idea(
            idea_id=f"voice-{uuid.uuid4().hex[:10]}",
            title=idea_title,
            content=transcript,
            source_kind="voice_note",
            status="inbox",
            tags=["voice-note"],
        )

    # ------------------------------------------------------------------
    # Drafts Workspace (.meijin/drafts/)
    # ------------------------------------------------------------------
    @app.get("/api/drafts")
    def list_drafts_api() -> list[dict[str, Any]]:
        published_runs = db.list_draft_runs(status="published")
        published_hashes = {str(r["source_hash"]) for r in published_runs}
        published_ids = {str(r["run_id"]) for r in published_runs}

        items: list[dict[str, Any]] = []
        for path in sorted(drafts_root.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True):
            content = _read_text_safe(path)
            content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
            stem_prefix = f"studio-{path.stem[:28]}-"
            is_published = content_hash in published_hashes or any(
                rid.startswith(stem_prefix) for rid in published_ids
            )
            first_heading = next(
                (ln[2:].strip() for ln in content.splitlines() if ln.startswith("# ")),
                path.stem,
            )
            words, _, avg = _cadence_stats(content)
            items.append(
                {
                    "filename": path.name,
                    "title": first_heading,
                    "word_count": words,
                    "avg_sentence_words": avg,
                    "modified_at": path.stat().st_mtime,
                    "published": is_published,
                }
            )
        return items

    @app.get("/api/drafts/{filename}")
    def get_draft_api(filename: str) -> dict[str, Any]:
        safe = _validate_filename(filename)
        target = drafts_root / safe
        if not target.exists():
            raise HTTPException(status_code=404, detail="Draft not found.")
        return {"filename": safe, "content": _read_text_safe(target)}

    @app.put("/api/drafts/{filename}")
    def save_draft_api(filename: str, req: DraftSaveRequest) -> dict[str, Any]:
        safe = _validate_filename(filename)
        if not safe.endswith(".md"):
            safe = f"{safe}.md"
        target = drafts_root / safe
        target.write_text(req.content, encoding="utf-8")
        return {"filename": safe, "saved": True}

    @app.post("/api/drafts/{filename}/publish")
    async def publish_draft_api(
        filename: str,
        req: DraftPublishRequest | None = None,
    ) -> dict[str, Any]:
        safe = _validate_filename(filename)
        if not safe.endswith(".md"):
            safe = f"{safe}.md"
        target = drafts_root / safe
        if req is not None and req.content is not None:
            target.write_text(req.content, encoding="utf-8")
        if not target.exists():
            raise HTTPException(status_code=404, detail="Draft not found.")

        content = _read_text_safe(target)
        if not content.strip():
            raise HTTPException(status_code=400, detail="Cannot publish an empty draft.")

        source_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        existing_pub = next(
            (r for r in db.list_draft_runs(status="published") if r["source_hash"] == source_hash),
            None,
        )
        if existing_pub is not None:
            return {
                "filename": safe,
                "run_id": existing_pub["run_id"],
                "status": "published",
                "already_published": True,
                "stances_created": [],
                "new_stances": [],
                "edges_created": [],
                "evolved_stance_ids": [],
                "token_cost_usd": 0.0,
            }

        run_id = f"studio-{target.stem[:28]}-{source_hash[:8]}"
        db.save_draft_run(
            run_id=run_id,
            source_hash=source_hash,
            status="passed",
            draft_text=content,
            citations=[],
        )
        threshold = (
            req.similarity_threshold if req is not None else DEFAULT_CONFLICT_SIMILARITY
        )
        try:
            result = await run_stance_graph(
                run_id=run_id,
                db=db,
                llm_client=llm_client_factory(),
                similarity_threshold=threshold,
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        all_by_id = {str(r["id"]): dict(r) for r in db.list_stances()}
        new_stances = []
        for sid in result.stances_created:
            row = all_by_id.get(sid)
            if row:
                row.pop("embedding", None)
                new_stances.append(row)

        return {
            "filename": safe,
            "run_id": result.run_id,
            "status": "published",
            "already_published": False,
            "stances_created": result.stances_created,
            "new_stances": new_stances,
            "edges_created": result.edges_created,
            "evolved_stance_ids": result.evolved_stance_ids,
            "token_cost_usd": result.token_cost_usd,
        }

    @app.post("/api/drafts/{filename}/compile")
    async def compile_draft_api(
        filename: str,
        req: DraftCompileRequest | None = None,
    ) -> dict[str, Any]:
        safe = _validate_filename(filename)
        if not safe.endswith(".md"):
            safe = f"{safe}.md"
        source_file = drafts_root / safe
        if req is not None and req.content is not None:
            source_file.write_text(req.content, encoding="utf-8")
        if not source_file.exists():
            raise HTTPException(status_code=404, detail="Draft not found.")

        raw_text = _read_text_safe(source_file)
        if not raw_text.strip():
            raise HTTPException(status_code=400, detail="Add notes or an outline before drafting.")

        target_format: TargetFormat = req.target_format if req is not None else "long_post"
        save_as_new = req.save_as_new_file if req is not None else False
        parsed = parse_source_file(source_file)
        contract = load_voice_contract(contract_file)

        try:
            result = await run_compile_graph(
                source=parsed,
                contract=contract,
                target_format=target_format,
                db=db,
                llm_client=llm_client_factory(),
                drafts_dir=drafts_root / "_runs",
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        # Ensure generated draft keeps a clean Markdown H1 title if the source had one.
        source_title = next(
            (ln.strip() for ln in raw_text.splitlines() if ln.strip().startswith("# ")),
            "",
        )
        compiled_text = result.draft_text.strip()
        if source_title and not compiled_text.startswith("# "):
            compiled_text = f"{source_title}\n\n{compiled_text}"
        compiled_text = compiled_text.rstrip() + "\n"

        out_name = safe
        if save_as_new:
            suffix = "note" if target_format == "short_post" else target_format
            out_name = f"{source_file.stem}_{suffix}.md"
        (drafts_root / out_name).write_text(compiled_text, encoding="utf-8")

        return {
            "filename": out_name,
            "run_id": result.run_id,
            "status": result.status,
            "target_format": result.target_format,
            "draft_text": compiled_text,
            "claims_count": len(result.claims),
            "citations_count": len(result.citations),
            "stance_hints": [h.model_dump(mode="json") for h in result.stance_hints],
            "lint_violations": [v.model_dump(mode="json") for v in result.lint_violations],
            "critic_score": result.critic_score,
            "grounding_passed": result.grounding_passed,
            "retry_count": result.retry_count,
            "token_cost_usd": result.token_cost_usd,
        }

    # ------------------------------------------------------------------
    # Stance Memory & Attribution Telemetry
    # ------------------------------------------------------------------
    @app.get("/api/stances")
    def get_stances_api(q: str | None = Query(default=None)) -> dict[str, Any]:
        all_rows = db.list_stances()
        by_id: dict[str, dict[str, Any]] = {}
        for row in all_rows:
            cleaned = dict(row)
            cleaned.pop("embedding", None)
            by_id[str(cleaned["id"])] = cleaned

        if q and q.strip():
            tokens = re.findall(r"[A-Za-z0-9_]+", q)
            raw_stances = (
                db.search_stances_fts(" OR ".join(tokens), limit=50)
                if tokens
                else all_rows
            )
        else:
            raw_stances = all_rows

        stances = []
        for row in raw_stances:
            cleaned = dict(row)
            cleaned.pop("embedding", None)
            stances.append(cleaned)

        enriched_edges = []
        for edge in db.list_stance_edges():
            src = by_id.get(str(edge["source_stance_id"]), {})
            tgt = by_id.get(str(edge["target_stance_id"]), {})
            enriched_edges.append(
                {
                    **edge,
                    "source_topic": src.get("topic_cluster", edge["source_stance_id"]),
                    "source_summary": src.get("position_summary", ""),
                    "source_status": src.get("status", "active"),
                    "target_topic": tgt.get("topic_cluster", edge["target_stance_id"]),
                    "target_summary": tgt.get("position_summary", ""),
                    "target_status": tgt.get("status", "evolved"),
                }
            )
        return {"stances": stances, "edges": enriched_edges}

    @app.get("/api/telemetry")
    def get_telemetry_api() -> dict[str, Any]:
        records = db.list_telemetry()
        baseline = (
            sum(rec.signal_score for rec in records) / len(records) if records else 0.0
        )
        by_hook = _compute_group_lift(records, key_fn="hook_pattern", baseline=baseline)
        by_pillar = _compute_group_lift(records, key_fn="content_pillar", baseline=baseline)
        return {
            "total_records": len(records),
            "baseline_signal_score": baseline,
            "by_hook_pattern": [r.model_dump(mode="json") for r in by_hook],
            "by_content_pillar": [r.model_dump(mode="json") for r in by_pillar],
            "records": [r.model_dump(mode="json") for r in records],
        }

    # ------------------------------------------------------------------
    # Cover Studio & Image Generation
    # ------------------------------------------------------------------
    @app.get("/api/images")
    def list_images_api() -> dict[str, Any]:
        def _scan(folder: Path, bucket: str) -> list[dict[str, Any]]:
            if not folder.exists():
                return []
            exts = {".png", ".jpg", ".jpeg", ".webp"}
            files = sorted(
                (p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in exts),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            return [
                {
                    "filename": p.name,
                    "bucket": bucket,
                    "url": f"/api/images/file/{bucket}/{p.name}",
                    "size_kb": max(1, p.stat().st_size // 1024),
                }
                for p in files
            ]

        return {
            "generated": _scan(images_root, "generated"),
            "references": _scan(refs_root, "references"),
            "palettes": list(COVER_PALETTES.keys()),
            "archetypes": list(SCENE_ARCHETYPES.keys()),
        }

    @app.get("/api/images/file/{bucket}/{filename}")
    def serve_image_file(bucket: str, filename: str) -> FileResponse:
        safe = _validate_filename(filename)
        bucket_map = {"generated": images_root, "references": refs_root}
        folder = bucket_map.get(bucket)
        if folder is None:
            raise HTTPException(status_code=400, detail="Invalid image bucket.")
        target = folder / safe
        if not target.exists():
            raise HTTPException(status_code=404, detail="Image not found.")
        return FileResponse(target)

    @app.post("/api/images/generate")
    async def generate_image_api(req: ImageGenerateRequest) -> dict[str, Any]:
        if req.draft_filename:
            safe = _validate_filename(req.draft_filename)
            draft_file = drafts_root / safe
            if not draft_file.exists():
                raise HTTPException(status_code=404, detail="Draft file not found.")
            temp_created = False
        elif req.draft_text and req.draft_text.strip():
            draft_file = drafts_root / f"_img_tmp_{uuid.uuid4().hex[:8]}.md"
            draft_file.write_text(req.draft_text, encoding="utf-8")
            temp_created = True
        else:
            raise HTTPException(status_code=400, detail="Provide draft_filename or draft_text.")

        out_name = f"cover-{uuid.uuid4().hex[:8]}.png"
        try:
            res = await generate_article_image(
                draft_path=draft_file,
                llm_client=llm_client_factory(),
                refs_dir=refs_root,
                output_path=images_root / out_name,
                eyebrow=req.eyebrow,
                series_label=req.series_label,
                metaphor_notes=req.metaphor_notes,
                palette=req.palette,
                archetype=req.archetype,
                aspect_ratio=req.aspect_ratio,
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        finally:
            if temp_created and draft_file.exists():
                draft_file.unlink()

        return {
            "filename": res.output_path.name,
            "url": f"/api/images/file/generated/{res.output_path.name}",
            "palette": res.palette,
            "archetype": res.archetype,
            "model": res.model,
            "reference_files": res.reference_files,
        }

    # ------------------------------------------------------------------
    # Inspiration Radar (RSS Feeds + Stance Overlap + Idea Harvester)
    # ------------------------------------------------------------------
    @app.get("/api/feeds")
    def list_feeds_api() -> list[dict[str, Any]]:
        return db.list_feeds()

    @app.post("/api/feeds")
    def add_feed_api(req: FeedCreateRequest) -> dict[str, Any]:
        url = req.url.strip()
        if not url.startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail="Feed URL must start with http:// or https://")
        return db.add_feed(
            feed_id=f"feed-{uuid.uuid4().hex[:8]}",
            title=req.title.strip(),
            url=url,
        )

    @app.delete("/api/feeds/{feed_id}")
    def delete_feed_api(feed_id: str) -> dict[str, bool]:
        if not db.delete_feed(feed_id):
            raise HTTPException(status_code=404, detail="Feed not found.")
        return {"deleted": True}

    @app.get("/api/feeds/articles")
    async def fetch_feed_articles_api(
        limit_per_feed: int = Query(default=5, ge=1, le=15),
    ) -> dict[str, Any]:
        feeds = db.list_feeds()
        collected = []
        errors: list[dict[str, str]] = []
        for feed in feeds:
            try:
                items = await fetch_feed_articles(
                    url=feed["url"],
                    feed_title=feed["title"],
                    limit=limit_per_feed,
                    fetch_fn=feed_fetch_fn,
                )
                collected.extend(attach_stance_matches(items, db, max_matches=2))
            except Exception as exc:
                errors.append({"feed": feed["title"], "error": str(exc)})
        collected.sort(key=lambda item: item.published_at or "", reverse=True)
        return {
            "articles": [item.model_dump(mode="json") for item in collected],
            "errors": errors,
        }

    @app.post("/api/feeds/harvest")
    def harvest_article_api(req: HarvestRequest) -> dict[str, Any]:
        parts = [f'> "{req.quote.strip()}"']
        if req.source_url.strip():
            parts.append(f"Source: {req.source_url.strip()}")
        if req.angle_note.strip():
            parts.append(f"My angle: {req.angle_note.strip()}")
        content = "\n\n".join(parts)
        tags = list(dict.fromkeys([*req.tags, "harvested"]))
        return db.save_idea(
            idea_id=f"harv-{uuid.uuid4().hex[:10]}",
            title=req.title.strip(),
            content=content,
            source_kind="harvest",
            status="spark",
            tags=tags,
        )

    # ------------------------------------------------------------------
    # Community Networking & Relationship Hub (local-first, manual share)
    # ------------------------------------------------------------------
    _WOMEN_MARKERS = ("girl", "women", "woman", "she ", "shewrites", "ladies", "her ")

    def _resolve_inspiration_focus(
        community: dict[str, Any] | None,
        explicit_focus: str | None = None,
    ) -> str:
        chosen = explicit_focus or (community or {}).get("inspiration_focus") or "auto"
        if chosen != "auto":
            return str(chosen)
        if community is None:
            return "all"
        haystack = " ".join(
            [
                str(community.get("name", "")),
                str(community.get("url", "")),
                str(community.get("notes", "")),
            ]
        ).lower()
        if any(marker in haystack for marker in _WOMEN_MARKERS):
            return "women_in_tech"
        return "applied_ai"

    async def _fetch_inspiration_picks(
        *,
        focus: str = "all",
        limit: int = 8,
    ) -> list[InspirationPiece]:
        feeds = db.list_feeds()
        skip_markers = ("digest for", "shop is now open", "in our she writes ai shop")

        def _is_women_feed(feed: dict[str, Any]) -> bool:
            haystack = f"{feed['title']} {feed['url']}".lower()
            return any(m in haystack for m in _WOMEN_MARKERS)

        if focus == "women_in_tech":
            selected_feeds = [f for f in feeds if _is_women_feed(f)] or feeds
        elif focus == "applied_ai":
            selected_feeds = [f for f in feeds if not _is_women_feed(f)] or feeds
        else:
            selected_feeds = feeds

        picks: list[InspirationPiece] = []
        for feed in selected_feeds[:6]:
            try:
                items = await fetch_feed_articles(
                    url=feed["url"],
                    feed_title=feed["title"],
                    limit=5,
                    fetch_fn=feed_fetch_fn,
                )
            except Exception:
                continue
            for item in items:
                title_low = item.title.lower()
                if any(marker in title_low for marker in skip_markers):
                    continue
                picks.append(
                    InspirationPiece(
                        title=item.title,
                        author=item.author,
                        publication=item.feed_title,
                        url=item.link,
                        excerpt=item.excerpt,
                    )
                )
                if len(picks) >= limit:
                    return picks
        return picks

    @app.get("/api/communities")
    def get_community_hub_api() -> dict[str, Any]:
        return {
            "today_weekday": datetime.now().strftime("%A"),
            "author_bio": db.get_setting("author_bio", ""),
            "communities": db.list_communities(),
            "relationships": db.list_relationships(),
            "logs": db.list_community_logs(limit=25),
        }

    @app.put("/api/settings/author-bio")
    def save_author_bio_api(req: AuthorBioRequest) -> dict[str, str]:
        saved = db.set_setting("author_bio", req.author_bio.strip())
        return {"author_bio": saved}

    @app.get("/api/communities/inspiration-picks")
    async def list_inspiration_picks_api(
        focus: Literal["auto", "women_in_tech", "applied_ai", "all"] = Query(default="all"),
        community_id: str | None = Query(default=None),
        limit: int = Query(default=8, ge=1, le=20),
    ) -> dict[str, Any]:
        community = db.get_community(community_id) if community_id else None
        resolved_focus = _resolve_inspiration_focus(
            community, explicit_focus=None if focus == "auto" else focus
        )
        picks = await _fetch_inspiration_picks(focus=resolved_focus, limit=limit)
        return {
            "focus": resolved_focus,
            "picks": [p.model_dump(mode="json") for p in picks],
        }

    @app.post("/api/communities")
    def create_community_api(req: CommunityCreateRequest) -> dict[str, Any]:
        return db.save_community(
            community_id=f"comm-{uuid.uuid4().hex[:8]}",
            name=req.name.strip(),
            platform=req.platform.strip() or "Substack Chat",
            url=req.url.strip(),
            ritual_name=req.ritual_name.strip(),
            cadence_day=req.cadence_day.strip() or "Anytime",
            traffic_tier=req.traffic_tier,
            inspiration_focus=req.inspiration_focus,
            notes=req.notes.strip(),
        )

    @app.delete("/api/communities/{community_id}")
    def delete_community_api(community_id: str) -> dict[str, bool]:
        if not db.delete_community(community_id):
            raise HTTPException(status_code=404, detail="Community not found.")
        return {"deleted": True}

    @app.post("/api/communities/{community_id}/log-share")
    def log_community_share_api(
        community_id: str,
        req: CommunityLogShareRequest,
    ) -> dict[str, Any]:
        updated = db.record_community_share(
            community_id=community_id,
            post_title=req.post_title.strip(),
            log_id=f"log-{uuid.uuid4().hex[:10]}",
            note=req.note.strip(),
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Community not found.")
        return updated

    @app.post("/api/communities/draft-blurb")
    async def draft_community_blurb_api(req: CommunityBlurbRequest) -> dict[str, Any]:
        community = db.get_community(req.community_id)
        if community is None:
            raise HTTPException(status_code=404, detail="Community not found.")
        safe = _validate_filename(req.draft_filename)
        draft_file = drafts_root / safe
        if not draft_file.exists():
            raise HTTPException(status_code=404, detail="Draft not found.")
        draft_text = _read_text_safe(draft_file)
        contract = load_voice_contract(contract_file)
        bio = (
            req.author_bio.strip()
            if req.author_bio is not None
            else db.get_setting("author_bio", "")
        )
        inspiration = req.inspiration
        if req.include_inspiration and inspiration is None:
            explicit = (
                None if req.inspiration_focus in (None, "auto") else req.inspiration_focus
            )
            resolved_focus = _resolve_inspiration_focus(
                community,
                explicit_focus=explicit,
            )
            picks = await _fetch_inspiration_picks(focus=resolved_focus, limit=1)
            inspiration = picks[0] if picks else None

        if req.mode == "llm":
            try:
                result = await build_community_blurb_llm(
                    community_name=community["name"],
                    ritual_name=community["ritual_name"],
                    community_notes=community["notes"],
                    draft_text=draft_text,
                    post_url=req.post_url,
                    angle_hint=req.angle_hint,
                    contract=contract,
                    llm_client=llm_client_factory(),
                    author_bio=bio,
                    inspiration=inspiration,
                )
            except Exception as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
        else:
            result = build_community_blurb_deterministic(
                community_name=community["name"],
                ritual_name=community["ritual_name"],
                draft_text=draft_text,
                post_url=req.post_url,
                contract=contract,
                author_bio=bio,
                inspiration=inspiration,
            )
        return result.model_dump(mode="json")

    @app.post("/api/relationships")
    def create_relationship_api(req: RelationshipCreateRequest) -> dict[str, Any]:
        return db.save_relationship(
            relationship_id=f"rel-{uuid.uuid4().hex[:8]}",
            name=req.name.strip(),
            publication=req.publication.strip(),
            url=req.url.strip(),
            community_id=req.community_id,
            topics=req.topics.strip(),
            status=req.status,
            notes=req.notes.strip(),
        )

    @app.delete("/api/relationships/{relationship_id}")
    def delete_relationship_api(relationship_id: str) -> dict[str, bool]:
        if not db.delete_relationship(relationship_id):
            raise HTTPException(status_code=404, detail="Relationship not found.")
        return {"deleted": True}

    @app.post("/api/relationships/{relationship_id}/engage")
    def engage_relationship_api(
        relationship_id: str,
        req: RelationshipEngageRequest,
    ) -> dict[str, Any]:
        updated = db.record_relationship_engagement(
            relationship_id=relationship_id,
            kind=req.kind,
            summary=req.summary.strip(),
            log_id=f"log-{uuid.uuid4().hex[:10]}",
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Relationship not found.")
        return updated

    # Serve built React Studio bundle when available; otherwise show a helpful setup page
    dist_path = Path(studio_dist_dir)
    if dist_path.exists() and (dist_path / "index.html").exists():
        assets_dir = dist_path / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str) -> FileResponse:
            _ = full_path
            return FileResponse(dist_path / "index.html")
    else:

        @app.get("/", response_class=HTMLResponse)
        def studio_not_built_page() -> HTMLResponse:
            return HTMLResponse(
                content=(
                    "<!doctype html><html><head><meta charset='utf-8'>"
                    "<title>Meijin Studio Setup</title>"
                    "<style>body{font-family:system-ui,sans-serif;background:#f6efe2;"
                    "color:#2a211b;max-width:680px;margin:64px auto;padding:0 24px;"
                    "line-height:1.6}code,pre{background:#fbf7ef;border:1px solid #dfd3be;"
                    "border-radius:8px}code{padding:2px 6px}pre{padding:14px 16px;"
                    "overflow-x:auto}a{color:#234785}</style></head><body>"
                    "<h1>Meijin Studio API is running</h1>"
                    "<p>The local FastAPI backend is live, but the React UI bundle "
                    "(<code>studio/dist</code>) has not been built yet on this clone.</p>"
                    "<pre>cd studio\nnpm ci\nnpm run build\ncd ..\nuv run meijin studio</pre>"
                    "<p>Meanwhile, inspect the live API directly: "
                    "<a href='/docs'>Interactive API Docs (/docs)</a> &middot; "
                    "<a href='/api/overview'>System Overview (/api/overview)</a></p>"
                    "</body></html>"
                )
            )

    return app
