import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Wand2,
  Save,
  Copy,
  Check,
  ShieldAlert,
  ShieldCheck,
  Eye,
  FileEdit,
  Ban,
  Plus,
  MessageSquarePlus,
  Sparkles,
  Trash2,
  Undo2,
  X,
  Loader2,
  Image as ImageIcon,
  Download,
  CheckCircle2,
} from 'lucide-react';
import { api } from '../api';
import {
  copyImageUrlToClipboard,
  embedCoverInMarkdown,
  extractEmbeddedCover,
  markdownToPreviewHtml,
  markdownToSubstackHtml,
} from '../markdown';

export default function EditorialStudio({
  seedDraft,
  onClearSeed,
  openDraftRequest,
  onClearOpenDraft,
  onPublished,
}) {
  const [drafts, setDrafts] = useState([]);
  const [activeFile, setActiveFile] = useState('');
  const [text, setText] = useState('');
  const [lintReport, setLintReport] = useState(null);
  const [preview, setPreview] = useState(false);
  const [copiedHtml, setCopiedHtml] = useState(false);
  const [copiedCover, setCopiedCover] = useState(false);
  const [covers, setCovers] = useState([]);
  const [coverPickerOpen, setCoverPickerOpen] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [publishResult, setPublishResult] = useState(null);
  const [publishError, setPublishError] = useState('');
  const [compileOpen, setCompileOpen] = useState(false);
  const [compileFormat, setCompileFormat] = useState('long_post');
  const [compileAsNew, setCompileAsNew] = useState(false);
  const [compiling, setCompiling] = useState(false);
  const [compileReport, setCompileReport] = useState(null);
  const [compileError, setCompileError] = useState('');
  const [savedNotice, setSavedNotice] = useState('');
  const [banInput, setBanInput] = useState('');
  const [newFilename, setNewFilename] = useState('');

  // Word-style inline review comments & local version undo
  const textareaRef = useRef(null);
  const [selection, setSelection] = useState(null); // { selected_text, line_number }
  const [composerOpen, setComposerOpen] = useState(false);
  const [commentNote, setCommentNote] = useState('');
  const [comments, setComments] = useState([]);
  const [revising, setRevising] = useState(false);
  const [reviseError, setReviseError] = useState('');
  const [appliedChanges, setAppliedChanges] = useState([]);
  const [history, setHistory] = useState([]); // [{ label, text }]

  async function refreshDrafts(selectFile = null) {
    const list = await api.listDrafts();
    setDrafts(list);
    const chosen = selectFile || activeFile || list[0]?.filename || '';
    if (chosen) {
      setActiveFile(chosen);
      try {
        const loaded = await api.getDraft(chosen);
        setText(loaded.content);
      } catch {
        // ignore if new unsaved draft
      }
    }
  }

  useEffect(() => {
    refreshDrafts();
    api
      .listImages()
      .then((res) => setCovers(res.generated || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (openDraftRequest?.filename) {
      refreshDrafts(openDraftRequest.filename).then(() => {
        if (openDraftRequest.preview) {
          setPreview(true);
        }
        setSavedNotice('Cover embedded');
        setTimeout(() => setSavedNotice(''), 2500);
      });
      if (onClearOpenDraft) onClearOpenDraft();
    }
  }, [openDraftRequest]);

  useEffect(() => {
    if (seedDraft) {
      const slug =
        seedDraft.title
          .toLowerCase()
          .replace(/[^a-z0-9]+/g, '_')
          .replace(/^_|_$/g, '')
          .slice(0, 42) || 'new_draft';
      const fname = `${slug}.md`;
      const initial = `# ${seedDraft.title}\n\n${seedDraft.content}\n`;
      setActiveFile(fname);
      setText(initial);
      setComments([]);
      setHistory([]);
      setSelection(null);
      setComposerOpen(false);
      setAppliedChanges([]);
      setReviseError('');
      api.saveDraft(fname, initial).then(() => refreshDrafts(fname));
      onClearSeed();
    }
  }, [seedDraft]);

  // Debounced instant deterministic voice lint (0 LLM calls)
  useEffect(() => {
    const timer = setTimeout(async () => {
      try {
        const res = await api.lint(text);
        setLintReport(res);
      } catch {
        // ignore transient errors
      }
    }, 180);
    return () => clearTimeout(timer);
  }, [text]);

  function pushHistory(label) {
    setHistory((prev) => [...prev.slice(-9), { label, text }]);
  }

  function handleUndo() {
    if (history.length === 0) return;
    const previous = history[history.length - 1];
    setText(previous.text);
    setHistory((prev) => prev.slice(0, -1));
    setSavedNotice(`Reverted (${previous.label})`);
    setTimeout(() => setSavedNotice(''), 2500);
  }

  function captureSelection() {
    const el = textareaRef.current;
    if (!el) return;
    const start = el.selectionStart ?? 0;
    const end = el.selectionEnd ?? 0;
    if (end <= start) {
      if (!composerOpen) {
        setSelection(null);
      }
      return;
    }
    const raw = text.slice(start, end).trim();
    if (!raw) {
      if (!composerOpen) {
        setSelection(null);
      }
      return;
    }
    const lineNumber = text.slice(0, start).split('\n').length;
    setSelection({ selected_text: raw, line_number: lineNumber });
  }

  function openComposerForDraft() {
    if (!selection) {
      const firstLine = text.split('\n').find((ln) => ln.trim()) || 'Full draft';
      setSelection({ selected_text: firstLine.slice(0, 120), line_number: 1 });
    }
    setPreview(false);
    setComposerOpen(true);
  }

  function handleAddComment(e) {
    e.preventDefault();
    if (!commentNote.trim()) return;
    const anchor = selection || {
      selected_text: (text.split('\n').find((ln) => ln.trim()) || 'Full draft').slice(0, 120),
      line_number: 1,
    };
    const item = {
      id: `cmt-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      selected_text: anchor.selected_text,
      comment: commentNote.trim(),
      line_number: anchor.line_number,
    };
    setComments((prev) => [...prev, item]);
    setCommentNote('');
    setSelection(null);
    setComposerOpen(false);
    setReviseError('');
  }

  function handleRemoveComment(id) {
    setComments((prev) => prev.filter((c) => c.id !== id));
  }

  async function applyComments(targetComments) {
    if (!targetComments.length || revising) return;
    setRevising(true);
    setReviseError('');
    try {
      const res = await api.revise(text, targetComments);
      pushHistory(`before ${targetComments.length} AI edit${targetComments.length === 1 ? '' : 's'}`);
      setText(res.revised_text);
      const appliedIds = new Set(targetComments.map((c) => c.id));
      setComments((prev) => prev.filter((c) => !appliedIds.has(c.id)));
      setAppliedChanges(res.applied_changes || []);
      const costStr = res.token_cost_usd > 0 ? ` ($${res.token_cost_usd.toFixed(4)})` : '';
      setSavedNotice(
        `Applied ${targetComments.length} comment${targetComments.length === 1 ? '' : 's'}${costStr}`
      );
      setTimeout(() => setSavedNotice(''), 4000);
    } catch (err) {
      setReviseError(err.message || 'AI revision failed. Your comments were preserved.');
    } finally {
      setRevising(false);
    }
  }

  async function handleSelectDraft(filename) {
    setActiveFile(filename);
    const loaded = await api.getDraft(filename);
    setText(loaded.content);
    setSavedNotice('');
    setComments([]);
    setHistory([]);
    setSelection(null);
    setComposerOpen(false);
    setAppliedChanges([]);
    setReviseError('');
    setPublishResult(null);
    setPublishError('');
    setCompileReport(null);
    setCompileError('');
    setCompileOpen(false);
  }

  async function handleSave() {
    if (!activeFile) return;
    await api.saveDraft(activeFile, text);
    setSavedNotice('Saved');
    await refreshDrafts(activeFile);
    setTimeout(() => setSavedNotice(''), 2000);
  }

  async function handlePublish() {
    if (!activeFile || publishing) return;
    setPublishing(true);
    setPublishError('');
    setPublishResult(null);
    try {
      const res = await api.publishDraft(activeFile, text);
      setPublishResult(res);
      setSavedNotice(
        res.already_published
          ? 'Already synced to Stance Memory'
          : `Published! +${res.stances_created.length} stances synced`
      );
      await refreshDrafts(activeFile);
      if (onPublished) onPublished();
      setTimeout(() => setSavedNotice(''), 4000);
    } catch (err) {
      setPublishError(err.message || 'Could not sync stances for this draft.');
    } finally {
      setPublishing(false);
    }
  }

  async function handleCompileDraft() {
    if (!activeFile || compiling || !text.trim()) return;
    setCompiling(true);
    setCompileError('');
    setCompileReport(null);
    try {
      const res = await api.compileDraft(activeFile, {
        content: text,
        target_format: compileFormat,
        save_as_new_file: compileAsNew,
      });
      if (!compileAsNew) {
        pushHistory('before Draft with AI');
        setText(res.draft_text);
      } else {
        setActiveFile(res.filename);
        setText(res.draft_text);
      }
      setCompileReport(res);
      setCompileOpen(false);
      await refreshDrafts(res.filename);
      setSavedNotice(
        `Drafted (${res.citations_count} grounded claims, $${res.token_cost_usd.toFixed(4)})`
      );
      setTimeout(() => setSavedNotice(''), 4000);
    } catch (err) {
      setCompileError(err.message || 'AI drafting failed. Your raw notes are untouched.');
    } finally {
      setCompiling(false);
    }
  }

  async function handleCreateDraft() {
    const clean = newFilename.trim().replace(/[^a-zA-Z0-9._-]/g, '_');
    if (!clean) return;
    const fname = clean.endsWith('.md') ? clean : `${clean}.md`;
    const starter = `# ${clean.replace(/\.md$/, '').replace(/[_-]+/g, ' ')}\n\n`;
    await api.saveDraft(fname, starter);
    setNewFilename('');
    setComments([]);
    setHistory([]);
    await refreshDrafts(fname);
  }

  async function handlePolish() {
    const res = await api.polish(text, 'deterministic');
    if (res.polished_text !== text) {
      pushHistory('before Polish');
      setText(res.polished_text);
    }
    setSavedNotice(
      `Polished (${res.section_breaks} breaks, ${res.italicized_highlights.length} highlights)`
    );
    setTimeout(() => setSavedNotice(''), 3000);
  }

  async function handleBanPhrase(e) {
    e.preventDefault();
    if (!banInput.trim()) return;
    await api.banPhrase(banInput.trim());
    setBanInput('');
    const res = await api.lint(text);
    setLintReport(res);
    setSavedNotice('Added to voice_contract.yaml');
    setTimeout(() => setSavedNotice(''), 2500);
  }

  async function handleCopySubstackHtml() {
    const html = markdownToSubstackHtml(text);
    try {
      const item = new ClipboardItem({
        'text/html': new Blob([html], { type: 'text/html' }),
        'text/plain': new Blob([text], { type: 'text/plain' }),
      });
      await navigator.clipboard.write([item]);
    } catch {
      await navigator.clipboard.writeText(text);
    }
    setCopiedHtml(true);
    setTimeout(() => setCopiedHtml(false), 2200);
  }

  async function handleCopyCover() {
    if (!embeddedCover) return;
    try {
      await copyImageUrlToClipboard(embeddedCover.url);
      setCopiedCover(true);
      setSavedNotice('Cover copied — press Ctrl+V in Substack');
      setTimeout(() => {
        setCopiedCover(false);
        setSavedNotice('');
      }, 2800);
    } catch {
      setSavedNotice('Use Download icon to save cover');
      setTimeout(() => setSavedNotice(''), 2800);
    }
  }

  async function handleEmbedCover(img) {
    const titleLine = text.split('\n').find((ln) => ln.startsWith('# '));
    const alt = titleLine ? `Cover: ${titleLine.slice(2).trim()}` : `Cover: ${img.filename}`;
    pushHistory('before embedding cover');
    const updated = embedCoverInMarkdown(text, img.url, alt);
    setText(updated);
    setCoverPickerOpen(false);
    if (activeFile) {
      await api.saveDraft(activeFile, updated);
    }
    setSavedNotice(`Embedded ${img.filename}`);
    setTimeout(() => setSavedNotice(''), 2500);
  }

  const embeddedCover = useMemo(() => extractEmbeddedCover(text), [text]);
  const previewHtml = useMemo(() => markdownToPreviewHtml(text), [text]);
  const violations = lintReport?.violations || [];
  const bounds = lintReport?.target_bounds || [10, 17.5];
  const avgWords = lintReport?.avg_sentence_words ?? 0;
  const cadenceInBounds = avgWords === 0 || (avgWords >= bounds[0] && avgWords <= bounds[1]);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      {/* Left: Draft List */}
      <aside className="lg:col-span-3 bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold">
            Drafts ({drafts.length})
          </h2>
        </div>

        <div className="flex gap-1.5">
          <input
            type="text"
            value={newFilename}
            onChange={(e) => setNewFilename(e.target.value)}
            placeholder="new_article.md"
            className="flex-1 min-w-0 bg-[var(--color-parchment)]/60 border border-[var(--color-border)] rounded-lg px-2.5 py-1.5 text-xs focus:outline-none focus:border-[var(--color-cobalt)]"
          />
          <button
            type="button"
            onClick={handleCreateDraft}
            className="px-2.5 py-1.5 rounded-lg bg-[var(--color-ink)] text-[var(--color-paper)] text-xs cursor-pointer"
            title="Create draft"
          >
            <Plus className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="space-y-1.5 max-h-[65vh] overflow-y-auto pr-1">
          {drafts.map((d) => (
            <button
              key={d.filename}
              type="button"
              onClick={() => handleSelectDraft(d.filename)}
              className={`w-full text-left px-3 py-2.5 rounded-xl border transition cursor-pointer ${
                d.filename === activeFile
                  ? 'bg-[var(--color-parchment)] border-[var(--color-cobalt)]/50'
                  : 'bg-transparent border-transparent hover:bg-[var(--color-parchment)]/50'
              }`}
            >
              <div className="flex items-center justify-between gap-1.5">
                <div className="font-medium text-sm text-[var(--color-ink)] truncate">{d.title}</div>
                {d.published && (
                  <span className="shrink-0 text-[9px] uppercase tracking-wider px-1.5 py-0.5 rounded-full bg-[var(--color-sage)]/15 text-[var(--color-sage)] font-semibold">
                    Published
                  </span>
                )}
              </div>
              <div className="flex items-center justify-between text-[11px] text-[var(--color-ink-muted)] mt-0.5">
                <span className="truncate font-[var(--font-mono)]">{d.filename}</span>
                <span>{d.word_count}w</span>
              </div>
            </button>
          ))}
        </div>
      </aside>

      {/* Center: Editor / Preview + Selection Comment Bar */}
      <section className="lg:col-span-6 bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl overflow-hidden shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-[var(--color-border)] bg-[var(--color-parchment)]/55">
          <div className="flex items-center gap-2 min-w-0">
            <span className="text-xs font-[var(--font-mono)] text-[var(--color-ink-muted)] truncate">
              {activeFile || 'No file selected'}
            </span>
            {savedNotice && (
              <span className="text-[11px] px-2 py-0.5 rounded-full bg-[var(--color-sage)]/15 text-[var(--color-sage)]">
                {savedNotice}
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {history.length > 0 && (
              <button
                type="button"
                onClick={handleUndo}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-paper)] text-xs font-medium cursor-pointer"
                title={`Undo (${history[history.length - 1].label})`}
              >
                <Undo2 className="w-3.5 h-3.5" />
                Undo ({history.length})
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                setCompileOpen((v) => !v);
                setCompileError('');
              }}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[var(--color-gold)]/20 border border-[var(--color-gold)]/50 text-[var(--color-ink)] text-xs font-medium cursor-pointer"
              title="Turn your raw notes or outline into a grounded, voice-checked draft (Graph A)"
            >
              <Sparkles className="w-3.5 h-3.5 text-[var(--color-gold)]" />
              Draft with AI
            </button>
            <button
              type="button"
              onClick={openComposerForDraft}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[var(--color-cobalt)]/40 bg-[var(--color-cobalt)]/10 text-[var(--color-cobalt)] text-xs font-medium cursor-pointer"
              title="Highlight text in the draft, then click to leave an AI rewrite note"
            >
              <MessageSquarePlus className="w-3.5 h-3.5" />
              Comment
            </button>
            <button
              type="button"
              onClick={() => setPreview((v) => !v)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-paper)] text-xs font-medium cursor-pointer"
            >
              {preview ? <FileEdit className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
              {preview ? 'Edit' : 'Preview'}
            </button>
            <button
              type="button"
              onClick={handlePolish}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[var(--color-cobalt)] text-white text-xs font-medium cursor-pointer"
              title="Apply Substack section breaks (***) and italicized highlights"
            >
              <Wand2 className="w-3.5 h-3.5" />
              Polish
            </button>
            <button
              type="button"
              onClick={() => setCoverPickerOpen((v) => !v)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-paper)] text-xs font-medium cursor-pointer"
              title="Insert or swap a generated cover image in this draft"
            >
              <ImageIcon className="w-3.5 h-3.5" />
              Cover
            </button>
            {embeddedCover && (
              <>
                <button
                  type="button"
                  onClick={handleCopyCover}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[var(--color-cobalt)]/40 bg-[var(--color-cobalt)]/10 text-[var(--color-cobalt)] text-xs font-medium cursor-pointer"
                  title="Copy embedded cover image to clipboard, then Ctrl+V inside Substack"
                >
                  {copiedCover ? (
                    <Check className="w-3.5 h-3.5 text-[var(--color-sage)]" />
                  ) : (
                    <Copy className="w-3.5 h-3.5" />
                  )}
                  {copiedCover ? 'Cover Copied' : 'Copy Cover'}
                </button>
                <a
                  href={embeddedCover.url}
                  download={embeddedCover.filename}
                  className="inline-flex items-center justify-center p-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-paper)] text-[var(--color-ink-muted)] hover:text-[var(--color-ink)]"
                  title={`Download ${embeddedCover.filename}`}
                >
                  <Download className="w-3.5 h-3.5" />
                </a>
              </>
            )}
            <button
              type="button"
              onClick={handleCopySubstackHtml}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-paper)] text-xs font-medium cursor-pointer"
              title="Copy formatted HTML for Substack body (H3/H4 headings, no duplicate title)"
            >
              {copiedHtml ? (
                <Check className="w-3.5 h-3.5 text-[var(--color-sage)]" />
              ) : (
                <Copy className="w-3.5 h-3.5" />
              )}
              {copiedHtml ? 'Copied HTML' : 'Copy Substack'}
            </button>
            <button
              type="button"
              onClick={handleSave}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[var(--color-ink)] text-[var(--color-paper)] text-xs font-medium cursor-pointer"
            >
              <Save className="w-3.5 h-3.5" />
              Save
            </button>
            <button
              type="button"
              disabled={!activeFile || publishing}
              onClick={handlePublish}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[var(--color-sage)] text-white text-xs font-medium cursor-pointer disabled:opacity-50"
              title="Mark this article published and run Graph B to extract stances & evolution edges into Stance Memory"
            >
              {publishing ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <CheckCircle2 className="w-3.5 h-3.5" />
              )}
              {publishing ? 'Syncing Stances...' : 'Mark Published'}
            </button>
          </div>
        </div>

        {/* Draft with AI (Graph A Grounded Compiler) Drawer */}
        {compileOpen && (
          <div className="p-3.5 bg-[var(--color-parchment)]/85 border-b border-[var(--color-gold)]/50 space-y-2.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-[var(--color-ink)] flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5 text-[var(--color-gold)]" />
                Turn these notes into a grounded, voice-checked draft
              </span>
              <button
                type="button"
                onClick={() => setCompileOpen(false)}
                className="p-0.5 text-[var(--color-ink-muted)] hover:text-[var(--color-ink)] cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            <p className="text-[11px] text-[var(--color-ink-muted)] leading-relaxed">
              Extracts verifiable claims from your current notes, checks your Stance Memory for
              overlaps or evolution hooks, drafts in your voice contract, and runs deterministic
              lint + grounding checks automatically. Your notes stay saved in Undo history.
            </p>
            <div className="flex flex-wrap items-center gap-2.5">
              <select
                value={compileFormat}
                onChange={(e) => {
                  const fmt = e.target.value;
                  setCompileFormat(fmt);
                  if (fmt === 'short_post' && (lintReport?.word_count ?? 0) > 350) {
                    setCompileAsNew(true);
                  }
                }}
                className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-lg px-2.5 py-1.5 text-xs"
              >
                <option value="long_post">Substack Essay (Long Post)</option>
                <option value="short_post">Substack Note (Short Post)</option>
                <option value="thread">LinkedIn / X Thread</option>
                <option value="carousel">Carousel Outline</option>
              </select>
              <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--color-ink-muted)] cursor-pointer">
                <input
                  type="checkbox"
                  checked={compileAsNew}
                  onChange={(e) => setCompileAsNew(e.target.checked)}
                />
                Save as a separate file (keep current draft intact)
              </label>
              <button
                type="button"
                disabled={compiling || !text.trim()}
                onClick={handleCompileDraft}
                className="ml-auto inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-[var(--color-cobalt)] text-white text-xs font-medium cursor-pointer disabled:opacity-50"
              >
                {compiling ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Sparkles className="w-3.5 h-3.5" />
                )}
                {compiling ? 'Compiling Draft...' : 'Generate Draft'}
              </button>
            </div>
            {compileError && (
              <div className="p-2 rounded-lg bg-[var(--color-terracotta)]/10 text-[var(--color-terracotta)]">
                {compileError}
              </div>
            )}
          </div>
        )}

        {/* Compile Audit Summary Banner */}
        {compileReport && (
          <div className="p-3.5 bg-[var(--color-cobalt)]/8 border-b border-[var(--color-cobalt)]/25 text-xs space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-[var(--color-cobalt)]">
                Draft compiled ({compileReport.status}) · {compileReport.citations_count}/
                {compileReport.claims_count} claims cited · Critic{' '}
                {compileReport.critic_score != null ? compileReport.critic_score.toFixed(2) : 'n/a'}{' '}
                · {compileReport.retry_count} retries · ${compileReport.token_cost_usd.toFixed(4)}
              </span>
              <button
                type="button"
                onClick={() => setCompileReport(null)}
                className="p-0.5 text-[var(--color-ink-muted)] hover:text-[var(--color-ink)] cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            {compileReport.stance_hints?.length > 0 && (
              <div className="space-y-1 text-[11px] text-[var(--color-ink)]">
                <div className="font-semibold text-[var(--color-gold)]">Stance Memory Notes:</div>
                <ul className="list-disc pl-4 space-y-0.5">
                  {compileReport.stance_hints.map((h, idx) => (
                    <li key={idx}>
                      <span className="font-[var(--font-mono)]">[{h.kind}]</span> {h.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}

        {/* Publish & Stance Sync Banner */}
        {publishError && (
          <div className="px-4 py-2.5 bg-[var(--color-terracotta)]/10 border-b border-[var(--color-terracotta)]/30 text-xs text-[var(--color-terracotta)] flex items-center justify-between gap-2">
            <span>Publish sync error: {publishError}</span>
            <button
              type="button"
              onClick={() => setPublishError('')}
              className="p-0.5 cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}
        {publishResult && (
          <div className="p-3.5 bg-[var(--color-sage)]/10 border-b border-[var(--color-sage)]/30 text-xs space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-[var(--color-sage)]">
                {publishResult.already_published
                  ? 'This exact version is already recorded as published in Stance Memory.'
                  : `Published & synced to Stance Memory (+${publishResult.stances_created.length} stances, ${publishResult.edges_created.length} evolution edge${publishResult.edges_created.length === 1 ? '' : 's'})`}
              </span>
              <button
                type="button"
                onClick={() => setPublishResult(null)}
                className="p-0.5 text-[var(--color-ink-muted)] hover:text-[var(--color-ink)] cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            {publishResult.new_stances?.length > 0 && (
              <ul className="space-y-1 text-[11px] text-[var(--color-ink)] list-disc pl-4">
                {publishResult.new_stances.map((st) => (
                  <li key={st.id}>
                    <span className="font-[var(--font-mono)] text-[var(--color-cobalt)]">
                      [{st.topic_cluster}]
                    </span>{' '}
                    {st.position_summary}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {/* Cover Picker Drawer */}
        {coverPickerOpen && (
          <div className="p-3.5 bg-[var(--color-parchment)]/80 border-b border-[var(--color-border)] space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-[var(--color-ink)]">
                Click a generated cover to embed at the top of this draft
              </span>
              <button
                type="button"
                onClick={() => setCoverPickerOpen(false)}
                className="p-1 text-[var(--color-ink-muted)] hover:text-[var(--color-ink)] cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            {covers.length === 0 ? (
              <p className="text-xs text-[var(--color-ink-muted)]">
                No generated covers yet. Create one in the Cover Studio tab.
              </p>
            ) : (
              <div className="grid grid-cols-3 gap-2">
                {covers.map((img) => (
                  <button
                    key={img.filename}
                    type="button"
                    onClick={() => handleEmbedCover(img)}
                    className="text-left rounded-xl overflow-hidden border border-[var(--color-border)] hover:border-[var(--color-cobalt)] bg-[var(--color-paper)] transition cursor-pointer"
                  >
                    <img
                      src={img.url}
                      alt={img.filename}
                      className="w-full aspect-[3/2] object-cover"
                    />
                    <div className="px-2 py-1 text-[10px] font-[var(--font-mono)] truncate text-[var(--color-ink-muted)]">
                      {img.filename}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Highlight-to-Comment Prompt Bar */}
        {!preview && selection && !composerOpen && (
          <div className="flex items-center justify-between gap-3 px-4 py-2 bg-[var(--color-gold)]/18 border-b border-[var(--color-gold)]/40 text-xs">
            <div className="min-w-0 truncate text-[var(--color-ink)]">
              <span className="font-[var(--font-mono)] text-[11px] text-[var(--color-ink-muted)] mr-2">
                line {selection.line_number}
              </span>
              <span className="italic">
                "{selection.selected_text.slice(0, 90)}
                {selection.selected_text.length > 90 ? '...' : ''}"
              </span>
            </div>
            <button
              type="button"
              onClick={() => setComposerOpen(true)}
              className="shrink-0 inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[var(--color-cobalt)] text-white text-xs font-medium cursor-pointer"
            >
              <MessageSquarePlus className="w-3.5 h-3.5" />
              Add Comment on Selection
            </button>
          </div>
        )}

        {/* Inline Comment Composer */}
        {!preview && composerOpen && selection && (
          <form
            onSubmit={handleAddComment}
            className="p-3.5 bg-[var(--color-parchment)]/85 border-b border-[var(--color-cobalt)]/35 space-y-2"
          >
            <div className="flex items-start justify-between gap-2 text-xs">
              <div className="min-w-0">
                <span className="font-[var(--font-mono)] text-[10px] uppercase tracking-wider text-[var(--color-cobalt)] mr-2">
                  Anchored line {selection.line_number}
                </span>
                <p className="italic text-[var(--color-ink-muted)] line-clamp-2 mt-0.5">
                  "{selection.selected_text}"
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setComposerOpen(false);
                  setCommentNote('');
                }}
                className="p-1 text-[var(--color-ink-muted)] hover:text-[var(--color-ink)] cursor-pointer"
                title="Cancel"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            <div className="flex gap-2">
              <input
                type="text"
                autoFocus
                value={commentNote}
                onChange={(e) => setCommentNote(e.target.value)}
                placeholder="Tell the AI how to rewrite this passage (e.g. make this more business-outcome driven)..."
                className="flex-1 min-w-0 bg-[var(--color-paper)] border border-[var(--color-border)] rounded-lg px-3 py-1.5 text-xs focus:outline-none focus:border-[var(--color-cobalt)]"
              />
              <button
                type="submit"
                className="px-3 py-1.5 rounded-lg bg-[var(--color-cobalt)] text-white text-xs font-medium cursor-pointer"
              >
                Add Comment
              </button>
            </div>
          </form>
        )}

        {preview ? (
          <div
            className="editorial-prose p-8 min-h-[68vh] max-h-[75vh] overflow-y-auto"
            dangerouslySetInnerHTML={{ __html: previewHtml }}
          />
        ) : (
          <textarea
            ref={textareaRef}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onSelect={captureSelection}
            onMouseUp={captureSelection}
            onKeyUp={captureSelection}
            placeholder="Write or select a draft... Highlight any phrase or paragraph to leave a Word-style AI rewrite comment."
            className="w-full min-h-[68vh] p-6 bg-transparent text-[15px] leading-relaxed font-[var(--font-sans)] focus:outline-none resize-y"
          />
        )}
      </section>

      {/* Right: AI Review Comments + Live Deterministic Voice Linter */}
      <aside className="lg:col-span-3 space-y-4">
        {/* AI Review Comments Panel */}
        <div className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold flex items-center gap-1.5">
              <MessageSquarePlus className="w-3.5 h-3.5 text-[var(--color-cobalt)]" />
              Review Comments ({comments.length})
            </h2>
            {comments.length > 0 && (
              <button
                type="button"
                disabled={revising}
                onClick={() => applyComments(comments)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[var(--color-cobalt)] text-white text-[11px] font-medium cursor-pointer disabled:opacity-60"
              >
                {revising ? (
                  <Loader2 className="w-3 h-3 animate-spin" />
                ) : (
                  <Sparkles className="w-3 h-3" />
                )}
                {revising ? 'Revising...' : 'Apply All'}
              </button>
            )}
          </div>

          {reviseError && (
            <div className="p-2.5 rounded-xl bg-[var(--color-terracotta)]/10 border border-[var(--color-terracotta)]/30 text-xs text-[var(--color-terracotta)]">
              {reviseError}
            </div>
          )}

          {comments.length === 0 ? (
            <p className="text-xs text-[var(--color-ink-muted)] leading-relaxed">
              Highlight any phrase or paragraph in the editor to anchor a note. The AI rewrites only
              commented passages, keeps the rest verbatim, and obeys <code>voice_contract.yaml</code>.
            </p>
          ) : (
            <div className="space-y-2 max-h-[34vh] overflow-y-auto pr-0.5">
              {comments.map((c) => (
                <div
                  key={c.id}
                  className="p-2.5 rounded-xl bg-[var(--color-parchment)]/75 border border-[var(--color-border)] text-xs space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-[var(--font-mono)] text-[10px] text-[var(--color-cobalt)]">
                      line {c.line_number || '?'}
                    </span>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        disabled={revising}
                        onClick={() => applyComments([c])}
                        className="px-2 py-0.5 rounded-md bg-[var(--color-cobalt)]/12 text-[var(--color-cobalt)] hover:bg-[var(--color-cobalt)]/20 text-[11px] font-medium cursor-pointer disabled:opacity-50"
                        title="Apply only this comment"
                      >
                        Apply
                      </button>
                      <button
                        type="button"
                        disabled={revising}
                        onClick={() => handleRemoveComment(c.id)}
                        className="p-1 text-[var(--color-ink-muted)] hover:text-[var(--color-terracotta)] cursor-pointer"
                        title="Delete comment"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                  <div className="italic text-[11px] text-[var(--color-ink-muted)] border-l-2 border-[var(--color-gold)] pl-2 line-clamp-2">
                    "{c.selected_text}"
                  </div>
                  <div className="text-[var(--color-ink)] font-medium leading-snug">
                    {c.comment}
                  </div>
                </div>
              ))}
            </div>
          )}

          {appliedChanges.length > 0 && (
            <div className="pt-2 border-t border-[var(--color-border)]/70 space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-[var(--color-sage)] font-semibold">
                Last AI Revision
              </div>
              <ul className="space-y-1 text-[11px] text-[var(--color-ink-muted)] list-disc pl-4">
                {appliedChanges.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {/* Live Voice Gate */}
        <div className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold">
              Live Voice Gate
            </h2>
            {violations.length === 0 ? (
              <span className="inline-flex items-center gap-1 text-xs font-medium text-[var(--color-sage)]">
                <ShieldCheck className="w-4 h-4" />
                Clean
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 text-xs font-medium text-[var(--color-terracotta)]">
                <ShieldAlert className="w-4 h-4" />
                {violations.length} issue{violations.length === 1 ? '' : 's'}
              </span>
            )}
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-xl bg-[var(--color-parchment)]/70 p-2.5">
              <div className="text-[11px] text-[var(--color-ink-muted)]">Words</div>
              <div className="font-[var(--font-mono)] text-lg font-medium">
                {lintReport?.word_count ?? 0}
              </div>
            </div>
            <div className="rounded-xl bg-[var(--color-parchment)]/70 p-2.5">
              <div className="text-[11px] text-[var(--color-ink-muted)]">
                Avg ({bounds[0]}–{bounds[1]})
              </div>
              <div
                className={`font-[var(--font-mono)] text-lg font-medium ${
                  cadenceInBounds ? 'text-[var(--color-sage)]' : 'text-[var(--color-terracotta)]'
                }`}
              >
                {avgWords}w
              </div>
            </div>
          </div>

          <div className="space-y-2 max-h-[32vh] overflow-y-auto">
            {violations.length === 0 ? (
              <p className="text-xs text-[var(--color-ink-muted)] leading-relaxed">
                0 deterministic violations against <code>voice_contract.yaml</code> (0 LLM calls).
              </p>
            ) : (
              violations.map((v, idx) => (
                <div
                  key={`${v.line_number}-${v.rule_id}-${idx}`}
                  className="p-2.5 rounded-xl bg-[var(--color-terracotta)]/8 border border-[var(--color-terracotta)]/25 text-xs space-y-0.5"
                >
                  <div className="flex items-center justify-between font-[var(--font-mono)] text-[11px] text-[var(--color-terracotta)]">
                    <span>{v.rule_id}</span>
                    <span>line {v.line_number}</span>
                  </div>
                  <div className="font-medium text-[var(--color-ink)]">"{v.matched_text}"</div>
                  <div className="text-[var(--color-ink-muted)]">{v.message}</div>
                </div>
              ))
            )}
          </div>
        </div>

        <form
          onSubmit={handleBanPhrase}
          className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-4 space-y-2.5"
        >
          <div className="flex items-center gap-1.5 text-xs uppercase tracking-[0.14em] text-[var(--color-ink-muted)] font-semibold">
            <Ban className="w-3.5 h-3.5 text-[var(--color-terracotta)]" />
            Quick-Ban Phrase
          </div>
          <p className="text-xs text-[var(--color-ink-muted)]">
            Spot an AI cliché? Append it directly to <code>voice_contract.yaml</code>.
          </p>
          <div className="flex gap-1.5">
            <input
              type="text"
              value={banInput}
              onChange={(e) => setBanInput(e.target.value)}
              placeholder="e.g. paradigm shift"
              className="flex-1 min-w-0 bg-[var(--color-parchment)]/60 border border-[var(--color-border)] rounded-lg px-2.5 py-1.5 text-xs focus:outline-none focus:border-[var(--color-terracotta)]"
            />
            <button
              type="submit"
              className="px-3 py-1.5 rounded-lg bg-[var(--color-terracotta)] text-white text-xs font-medium cursor-pointer"
            >
              Ban
            </button>
          </div>
        </form>
      </aside>
    </div>
  );
}
