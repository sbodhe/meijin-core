import { useEffect, useRef, useState } from 'react';
import { Mic, Square, Send, Trash2, Sparkles, ArrowUpRight, Tag } from 'lucide-react';
import { api } from '../api';

export default function CaptureInbox({ onOpenInStudio }) {
  const [ideas, setIdeas] = useState([]);
  const [title, setTitle] = useState('');
  const [content, setContent] = useState('');
  const [tags, setTags] = useState('');
  const [recording, setRecording] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const recorderRef = useRef(null);
  const chunksRef = useRef([]);

  async function refresh() {
    try {
      const data = await api.listIdeas();
      setIdeas(data);
    } catch (err) {
      setError(err.message);
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  async function handleSaveIdea(e) {
    e.preventDefault();
    if (!content.trim()) return;
    setBusy(true);
    setError('');
    try {
      const autoTitle = title.trim() || content.trim().split('\n')[0].slice(0, 64);
      const parsedTags = tags
        .split(',')
        .map((t) => t.trim())
        .filter(Boolean);
      await api.createIdea({
        title: autoTitle,
        content: content.trim(),
        source_kind: 'note',
        tags: parsedTags,
      });
      setTitle('');
      setContent('');
      setTags('');
      setStatusMsg('Saved to Idea Bank.');
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function startRecording() {
    setError('');
    setStatusMsg('');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || 'audio/webm' });
        setBusy(true);
        setStatusMsg('Transcribing voice note with Gemini...');
        try {
          await api.transcribeVoiceNote(blob, title.trim() || 'Voice Note');
          setTitle('');
          setStatusMsg('Voice note transcribed and added to Idea Bank.');
          await refresh();
        } catch (err) {
          setError(`Transcription failed: ${err.message}`);
          setStatusMsg('');
        } finally {
          setBusy(false);
        }
      };
      recorderRef.current = recorder;
      recorder.start();
      setRecording(true);
      setStatusMsg('Recording voice note... click Stop when done.');
    } catch (err) {
      setError(`Microphone access unavailable: ${err.message}`);
    }
  }

  function stopRecording() {
    if (recorderRef.current && recording) {
      recorderRef.current.stop();
      setRecording(false);
    }
  }

  async function handleDelete(id) {
    await api.deleteIdea(id);
    await refresh();
  }

  return (
    <div className="max-w-5xl mx-auto space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs uppercase tracking-[0.18em] text-[var(--color-ink-muted)]">
            Capture Inbox
          </p>
          <h1 className="font-[var(--font-serif)] text-4xl text-[var(--color-ink)] mt-1">
            Dump raw thoughts and voice notes.
          </h1>
        </div>
        <button
          type="button"
          onClick={recording ? stopRecording : startRecording}
          disabled={busy}
          className={`inline-flex items-center gap-2 px-4 py-2.5 rounded-full text-sm font-medium transition cursor-pointer ${
            recording
              ? 'bg-[var(--color-terracotta)] text-white shadow-sm'
              : 'bg-[var(--color-cobalt)] text-white hover:opacity-95'
          }`}
        >
          {recording ? <Square className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
          {recording ? 'Stop & Transcribe' : 'Record Voice Note'}
        </button>
      </div>

      {statusMsg && (
        <div className="px-4 py-2.5 rounded-lg bg-[var(--color-sage)]/12 border border-[var(--color-sage)]/30 text-sm text-[var(--color-sage)]">
          {statusMsg}
        </div>
      )}
      {error && (
        <div className="px-4 py-2.5 rounded-lg bg-[var(--color-terracotta)]/10 border border-[var(--color-terracotta)]/30 text-sm text-[var(--color-terracotta)]">
          {error}
        </div>
      )}

      <form
        onSubmit={handleSaveIdea}
        className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-5 space-y-3 shadow-xs"
      >
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Working title or spark (optional)"
            className="md:col-span-2 bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3.5 py-2 text-sm focus:outline-none focus:border-[var(--color-cobalt)]"
          />
          <input
            type="text"
            value={tags}
            onChange={(e) => setTags(e.target.value)}
            placeholder="Tags (e.g. agents, leadership)"
            className="bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3.5 py-2 text-sm focus:outline-none focus:border-[var(--color-cobalt)]"
          />
        </div>
        <textarea
          rows={5}
          value={content}
          onChange={(e) => setContent(e.target.value)}
          placeholder="Drop a messy reaction after a meeting, a customer quote, an excerpt from an article, or a half-formed take..."
          className="w-full bg-[var(--color-parchment)]/40 border border-[var(--color-border)] rounded-xl p-3.5 text-sm leading-relaxed focus:outline-none focus:border-[var(--color-cobalt)]"
        />
        <div className="flex justify-between items-center">
          <span className="text-xs text-[var(--color-ink-muted)]">
            Stored locally in <code>.meijin/store.db</code>
          </span>
          <button
            type="submit"
            disabled={busy || !content.trim()}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[var(--color-ink)] text-[var(--color-paper)] text-sm font-medium disabled:opacity-40 cursor-pointer"
          >
            <Send className="w-3.5 h-3.5" />
            Save to Idea Bank
          </button>
        </div>
      </form>

      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold">
            Captured Ideas ({ideas.length})
          </h2>
        </div>

        {ideas.length === 0 ? (
          <div className="bg-[var(--color-paper)] border border-dashed border-[var(--color-border)] rounded-2xl p-8 text-center text-sm text-[var(--color-ink-muted)]">
            No ideas captured yet. Record a quick voice note or paste a raw thought above.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {ideas.map((idea) => (
              <div
                key={idea.id}
                className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-4 flex flex-col justify-between gap-3"
              >
                <div>
                  <div className="flex items-center justify-between gap-2 mb-1.5">
                    <span className="inline-flex items-center gap-1 text-[11px] uppercase tracking-wider px-2 py-0.5 rounded-full bg-[var(--color-parchment-deep)] text-[var(--color-ink-muted)]">
                      {idea.source_kind === 'voice_note' ? (
                        <Mic className="w-3 h-3 text-[var(--color-terracotta)]" />
                      ) : (
                        <Sparkles className="w-3 h-3 text-[var(--color-gold)]" />
                      )}
                      {idea.source_kind}
                    </span>
                    <span className="text-[11px] text-[var(--color-ink-muted)]">
                      {idea.created_at?.slice(0, 10)}
                    </span>
                  </div>
                  <h3 className="font-[var(--font-serif)] text-xl leading-snug text-[var(--color-ink)]">
                    {idea.title}
                  </h3>
                  <p className="text-sm text-[var(--color-ink-muted)] mt-1.5 line-clamp-4 whitespace-pre-wrap">
                    {idea.content}
                  </p>
                  {idea.tags?.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 mt-2.5">
                      {idea.tags.map((tag) => (
                        <span
                          key={tag}
                          className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded bg-[var(--color-cobalt)]/10 text-[var(--color-cobalt)]"
                        >
                          <Tag className="w-2.5 h-2.5" />
                          {tag}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
                <div className="flex items-center justify-between pt-2 border-t border-[var(--color-border)]/70">
                  <button
                    type="button"
                    onClick={() => onOpenInStudio(idea)}
                    className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--color-cobalt)] hover:underline cursor-pointer"
                  >
                    Open in Editorial Studio
                    <ArrowUpRight className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(idea.id)}
                    className="text-[var(--color-ink-muted)] hover:text-[var(--color-terracotta)] cursor-pointer"
                    title="Delete idea"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
