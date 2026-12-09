import { useEffect, useMemo, useState } from 'react';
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
} from 'lucide-react';
import { api } from '../api';
import { markdownToSubstackHtml } from '../markdown';

export default function EditorialStudio({ seedDraft, onClearSeed }) {
  const [drafts, setDrafts] = useState([]);
  const [activeFile, setActiveFile] = useState('');
  const [text, setText] = useState('');
  const [lintReport, setLintReport] = useState(null);
  const [preview, setPreview] = useState(false);
  const [copiedHtml, setCopiedHtml] = useState(false);
  const [savedNotice, setSavedNotice] = useState('');
  const [banInput, setBanInput] = useState('');
  const [newFilename, setNewFilename] = useState('');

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
  }, []);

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

  async function handleSelectDraft(filename) {
    setActiveFile(filename);
    const loaded = await api.getDraft(filename);
    setText(loaded.content);
    setSavedNotice('');
  }

  async function handleSave() {
    if (!activeFile) return;
    await api.saveDraft(activeFile, text);
    setSavedNotice('Saved');
    await refreshDrafts(activeFile);
    setTimeout(() => setSavedNotice(''), 2000);
  }

  async function handleCreateDraft() {
    const clean = newFilename.trim().replace(/[^a-zA-Z0-9._-]/g, '_');
    if (!clean) return;
    const fname = clean.endsWith('.md') ? clean : `${clean}.md`;
    const starter = `# ${clean.replace(/\.md$/, '').replace(/[_-]+/g, ' ')}\n\n`;
    await api.saveDraft(fname, starter);
    setNewFilename('');
    await refreshDrafts(fname);
  }

  async function handlePolish() {
    const res = await api.polish(text, 'deterministic');
    setText(res.polished_text);
    setSavedNotice(`Polished (${res.section_breaks} breaks, ${res.italicized_highlights.length} highlights)`);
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

  const previewHtml = useMemo(() => markdownToSubstackHtml(text), [text]);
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
              <div className="font-medium text-sm text-[var(--color-ink)] truncate">{d.title}</div>
              <div className="flex items-center justify-between text-[11px] text-[var(--color-ink-muted)] mt-0.5">
                <span className="truncate font-[var(--font-mono)]">{d.filename}</span>
                <span>{d.word_count}w</span>
              </div>
            </button>
          ))}
        </div>
      </aside>

      {/* Center: Editor / Preview */}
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
          <div className="flex items-center gap-1.5">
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
              onClick={handleCopySubstackHtml}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-paper)] text-xs font-medium cursor-pointer"
              title="Copy formatted HTML for Substack"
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
          </div>
        </div>

        {preview ? (
          <div
            className="editorial-prose p-8 min-h-[68vh] max-h-[75vh] overflow-y-auto"
            dangerouslySetInnerHTML={{ __html: previewHtml }}
          />
        ) : (
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Write or select a draft..."
            className="w-full min-h-[68vh] p-6 bg-transparent text-[15px] leading-relaxed font-[var(--font-sans)] focus:outline-none resize-y"
          />
        )}
      </section>

      {/* Right: Live Deterministic Voice Linter */}
      <aside className="lg:col-span-3 space-y-4">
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

          <div className="space-y-2 max-h-[38vh] overflow-y-auto">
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
