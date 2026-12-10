function escapeHtml(raw) {
  return raw
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function escapeAttr(raw) {
  return escapeHtml(raw).replace(/"/g, '&quot;');
}

function formatInline(text) {
  return escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/`(.+?)`/g, '<code>$1</code>');
}

const IMAGE_LINE_RE = /^!\[([^\]]*)\]\(([^)]+)\)$/;

export function extractEmbeddedCover(markdown) {
  for (const rawLine of markdown.replace(/\r\n/g, '\n').split('\n')) {
    const match = rawLine.trim().match(IMAGE_LINE_RE);
    if (match) {
      const url = match[2].trim();
      const filename = url.split('/').pop() || 'cover.jpg';
      return { alt: match[1].trim() || 'Cover image', url, filename };
    }
  }
  return null;
}

export function embedCoverInMarkdown(markdown, imageUrl, altText = 'Cover image') {
  const imageLine = `![${altText}](${imageUrl})`;
  const normalized = markdown.replace(/\r\n/g, '\n');
  const lines = normalized.split('\n');

  // Replace existing embedded image if already present near top of draft
  const existingIdx = lines.findIndex((ln) => IMAGE_LINE_RE.test(ln.trim()));
  if (existingIdx !== -1) {
    lines[existingIdx] = imageLine;
    return lines.join('\n');
  }

  // Insert right after the leading # Title heading if present
  const titleIdx = lines.findIndex((ln) => ln.trim().startsWith('# '));
  if (titleIdx !== -1) {
    const before = lines.slice(0, titleIdx + 1);
    const after = lines.slice(titleIdx + 1);
    while (after.length > 0 && after[0].trim() === '') {
      after.shift();
    }
    return [...before, '', imageLine, '', ...after].join('\n');
  }

  return `${imageLine}\n\n${normalized.trimStart()}`;
}

export async function copyImageUrlToClipboard(url) {
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`Could not fetch image (${res.status})`);
  }
  const blob = await res.blob();

  // ClipboardItem on Chrome/Edge requires image/png; transcode JPEG/WebP via canvas.
  let pngBlob = blob;
  if (blob.type !== 'image/png') {
    const bitmap = await createImageBitmap(blob);
    const canvas = document.createElement('canvas');
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(bitmap, 0, 0);
    pngBlob = await new Promise((resolve, reject) => {
      canvas.toBlob((out) => (out ? resolve(out) : reject(new Error('PNG export failed'))), 'image/png');
    });
  }

  await navigator.clipboard.write([new ClipboardItem({ 'image/png': pngBlob })]);
}

function renderMarkdown(markdown, { forSubstackClipboard = false } = {}) {
  const blocks = markdown.replace(/\r\n/g, '\n').split(/\n\s*\n/);
  const parts = [];
  let skippedLeadingTitle = false;

  for (const rawBlock of blocks) {
    const block = rawBlock.trim();
    if (!block) continue;

    const imageMatch = block.match(IMAGE_LINE_RE);
    if (imageMatch) {
      const alt = imageMatch[1].trim() || 'Cover image';
      const src = imageMatch[2].trim();
      // Substack cannot fetch localhost /api/images URLs from pasted HTML; users paste via Copy Cover
      if (forSubstackClipboard && src.startsWith('/api/')) {
        continue;
      }
      parts.push(
        `<figure class="editorial-cover"><img src="${escapeAttr(src)}" alt="${escapeAttr(alt)}" style="width:100%;border-radius:12px;margin:1.25rem 0;display:block;" /></figure>`
      );
      continue;
    }

    if (/^(?:[-*_]\s*){3,}$/.test(block)) {
      parts.push('<hr />');
      continue;
    }

    if (block.split('\n').every((line) => line.trim().startsWith('>'))) {
      const quoteBody = block
        .split('\n')
        .map((line) => line.trim().replace(/^>\s?/, ''))
        .join('<br />');
      if (forSubstackClipboard) {
        parts.push(`<blockquote><p>${formatInline(quoteBody)}</p></blockquote>`);
      } else {
        parts.push(
          `<blockquote class="editorial-pullquote"><p>${formatInline(quoteBody)}</p></blockquote>`
        );
      }
      continue;
    }

    if (block.startsWith('### ')) {
      const tag = forSubstackClipboard ? 'h4' : 'h3';
      parts.push(`<${tag}>${formatInline(block.slice(4))}</${tag}>`);
      continue;
    }

    if (block.startsWith('## ')) {
      const tag = forSubstackClipboard ? 'h3' : 'h2';
      parts.push(`<${tag}>${formatInline(block.slice(3))}</${tag}>`);
      continue;
    }

    if (block.startsWith('# ')) {
      // Substack has a dedicated Title field above the body, so omit the leading H1 on copy
      if (forSubstackClipboard && !skippedLeadingTitle) {
        skippedLeadingTitle = true;
        continue;
      }
      const tag = forSubstackClipboard ? 'h2' : 'h1';
      parts.push(`<${tag}>${formatInline(block.slice(2))}</${tag}>`);
      continue;
    }

    const joined = block
      .split('\n')
      .map((line) => line.trim())
      .join('<br />');
    parts.push(`<p>${formatInline(joined)}</p>`);
  }

  return parts.join('\n');
}

export function markdownToPreviewHtml(markdown) {
  return renderMarkdown(markdown, { forSubstackClipboard: false });
}

export function markdownToSubstackHtml(markdown) {
  return renderMarkdown(markdown, { forSubstackClipboard: true });
}
