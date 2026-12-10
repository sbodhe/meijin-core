import { useEffect, useState } from 'react';
import {
  Sparkles,
  Image as ImageIcon,
  Download,
  Copy,
  Check,
  FilePlus2,
} from 'lucide-react';
import { api } from '../api';
import { copyImageUrlToClipboard, embedCoverInMarkdown } from '../markdown';

const PALETTE_SWATCHES = {
  auto: '#6e5e52',
  indigo: '#234785',
  terracotta: '#b84a2e',
  sage: '#4d6b53',
  ochre: '#c78c2d',
  parchment: '#e5d5b7',
};

export default function CoverStudio({ onOpenDraftInStudio }) {
  const [data, setData] = useState({ generated: [], references: [], palettes: [], archetypes: [] });
  const [drafts, setDrafts] = useState([]);
  const [draftFile, setDraftFile] = useState('');
  const [series, setSeries] = useState('');
  const [palette, setPalette] = useState('auto');
  const [archetype, setArchetype] = useState('auto');
  const [metaphor, setMetaphor] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [copiedImg, setCopiedImg] = useState('');
  const [embeddingImg, setEmbeddingImg] = useState('');

  async function refresh() {
    const [imgs, drs] = await Promise.all([api.listImages(), api.listDrafts()]);
    setData(imgs);
    setDrafts(drs);
    if (!draftFile && drs[0]) setDraftFile(drs[0].filename);
  }

  useEffect(() => {
    refresh();
  }, []);

  async function handleGenerate(e) {
    e.preventDefault();
    if (!draftFile) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const res = await api.generateImage({
        draft_filename: draftFile,
        series_label: series,
        palette,
        archetype,
        metaphor_notes: metaphor,
      });
      setNotice(`Generated ${res.filename} (${res.palette} / ${res.archetype})`);
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleEmbedInDraft(img) {
    if (!draftFile) return;
    setEmbeddingImg(img.filename);
    setError('');
    try {
      const loaded = await api.getDraft(draftFile);
      const selectedMeta = drafts.find((d) => d.filename === draftFile);
      const alt = selectedMeta ? `Cover: ${selectedMeta.title}` : `Cover: ${img.filename}`;
      const updated = embedCoverInMarkdown(loaded.content, img.url, alt);
      await api.saveDraft(draftFile, updated);
      setNotice(`Embedded ${img.filename} into ${draftFile}`);
      if (onOpenDraftInStudio) {
        onOpenDraftInStudio(draftFile, { preview: true });
      }
    } catch (err) {
      setError(err.message || 'Could not embed cover into draft.');
    } finally {
      setEmbeddingImg('');
    }
  }

  async function handleCopyImage(img) {
    setError('');
    try {
      await copyImageUrlToClipboard(img.url);
      setCopiedImg(img.filename);
      setNotice(`Copied ${img.filename} to clipboard — press Ctrl+V directly inside Substack!`);
      setTimeout(() => setCopiedImg(''), 2500);
    } catch (err) {
      setError(err.message || 'Clipboard copy blocked by browser; use Download instead.');
    }
  }

  return (
    <div className="max-w-6xl mx-auto space-y-6">
      <div>
        <p className="text-xs uppercase tracking-[0.18em] text-[var(--color-ink-muted)]">
          Cover Image Studio
        </p>
        <h1 className="font-[var(--font-serif)] text-4xl text-[var(--color-ink)] mt-1">
          Style-matched covers across 5 palettes & 6 visual worlds.
        </h1>
      </div>

      <form
        onSubmit={handleGenerate}
        className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-5 space-y-4"
      >
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label className="block text-xs text-[var(--color-ink-muted)] mb-1">
              Target Draft (for generating & embedding)
            </label>
            <select
              value={draftFile}
              onChange={(e) => setDraftFile(e.target.value)}
              className="w-full bg-[var(--color-parchment)]/60 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            >
              {drafts.map((d) => (
                <option key={d.filename} value={d.filename}>
                  {d.title} ({d.filename})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs text-[var(--color-ink-muted)] mb-1">
              Series Subtitle
            </label>
            <input
              type="text"
              value={series}
              onChange={(e) => setSeries(e.target.value)}
              placeholder="THE 42 PROBLEM / PART 5"
              className="w-full bg-[var(--color-parchment)]/60 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs text-[var(--color-ink-muted)] mb-1">
              Scene Archetype
            </label>
            <select
              value={archetype}
              onChange={(e) => setArchetype(e.target.value)}
              className="w-full bg-[var(--color-parchment)]/60 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            >
              <option value="auto">auto (non-desk rotation)</option>
              {data.archetypes.map((a) => (
                <option key={a} value={a}>
                  {a}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-[var(--color-ink-muted)] mr-1">Palette:</span>
          {['auto', ...data.palettes].map((p) => (
            <button
              key={p}
              type="button"
              onClick={() => setPalette(p)}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs border cursor-pointer ${
                palette === p
                  ? 'border-[var(--color-ink)] bg-[var(--color-ink)] text-[var(--color-paper)]'
                  : 'border-[var(--color-border)] bg-[var(--color-parchment)]/50'
              }`}
            >
              <span
                className="w-2.5 h-2.5 rounded-full"
                style={{ backgroundColor: PALETTE_SWATCHES[p] || '#888' }}
              />
              {p}
            </button>
          ))}
        </div>

        <input
          type="text"
          value={metaphor}
          onChange={(e) => setMetaphor(e.target.value)}
          placeholder="Optional visual metaphor (e.g., drifting paper boats vs. one solid lit lighthouse)"
          className="w-full bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3.5 py-2 text-sm"
        />

        {notice && (
          <div className="text-xs text-[var(--color-sage)] bg-[var(--color-sage)]/10 px-3 py-2 rounded-lg">
            {notice}
          </div>
        )}
        {error && (
          <div className="text-xs text-[var(--color-terracotta)] bg-[var(--color-terracotta)]/10 px-3 py-2 rounded-lg">
            {error}
          </div>
        )}

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={busy || !draftFile}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[var(--color-cobalt)] text-white text-sm font-medium disabled:opacity-40 cursor-pointer"
          >
            <Sparkles className="w-4 h-4" />
            {busy ? 'Generating Cover...' : 'Generate New Cover'}
          </button>
        </div>
      </form>

      <section className="space-y-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold flex items-center gap-1.5">
            <ImageIcon className="w-3.5 h-3.5" />
            Generated Covers ({data.generated.length})
          </h2>
          <span className="text-xs text-[var(--color-ink-muted)]">
            Embed into your selected draft for Preview, or click Copy Image and press Ctrl+V directly inside Substack
          </span>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {data.generated.map((img) => (
            <div
              key={img.filename}
              className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl overflow-hidden flex flex-col"
            >
              <img src={img.url} alt={img.filename} className="w-full aspect-[3/2] object-cover" />
              <div className="p-3 space-y-2.5">
                <div className="text-xs text-[var(--color-ink-muted)] flex justify-between font-[var(--font-mono)]">
                  <span className="truncate">{img.filename}</span>
                  <span>{img.size_kb} KB</span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    disabled={!draftFile || embeddingImg === img.filename}
                    onClick={() => handleEmbedInDraft(img)}
                    className="flex-1 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-[var(--color-ink)] text-[var(--color-paper)] text-xs font-medium cursor-pointer disabled:opacity-40"
                    title={`Insert into ${draftFile || 'draft'} and preview in Editorial Studio`}
                  >
                    <FilePlus2 className="w-3.5 h-3.5" />
                    {embeddingImg === img.filename ? 'Embedding...' : 'Embed in Draft'}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleCopyImage(img)}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-[var(--color-cobalt)]/40 bg-[var(--color-cobalt)]/10 text-[var(--color-cobalt)] text-xs font-medium cursor-pointer"
                    title="Copy image to clipboard so you can Ctrl+V straight into Substack"
                  >
                    {copiedImg === img.filename ? (
                      <Check className="w-3.5 h-3.5 text-[var(--color-sage)]" />
                    ) : (
                      <Copy className="w-3.5 h-3.5" />
                    )}
                    {copiedImg === img.filename ? 'Copied' : 'Copy'}
                  </button>
                  <a
                    href={img.url}
                    download={img.filename}
                    className="inline-flex items-center justify-center p-1.5 rounded-lg border border-[var(--color-border)] text-[var(--color-ink-muted)] hover:text-[var(--color-ink)]"
                    title="Download image file"
                  >
                    <Download className="w-3.5 h-3.5" />
                  </a>
                </div>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="space-y-3">
        <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold">
          Substack Reference Archive ({data.references.length})
        </h2>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {data.references.slice(0, 12).map((img) => (
            <div
              key={img.filename}
              className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-xl overflow-hidden"
            >
              <img src={img.url} alt={img.filename} className="w-full aspect-[3/2] object-cover" />
              <div className="px-2.5 py-1.5 text-[11px] text-[var(--color-ink-muted)] truncate">
                {img.filename.replace(/-cover\.(png|jpg)$/, '')}
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
