function escapeHtml(raw) {
  return raw
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function formatInline(text) {
  return escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/`(.+?)`/g, '<code>$1</code>');
}

export function markdownToSubstackHtml(markdown) {
  const blocks = markdown.replace(/\r\n/g, '\n').split(/\n\s*\n/);
  const parts = [];

  for (const rawBlock of blocks) {
    const block = rawBlock.trim();
    if (!block) continue;

    if (/^(?:[-*_]\s*){3,}$/.test(block)) {
      parts.push('<hr />');
      continue;
    }
    if (block.startsWith('### ')) {
      parts.push(`<h3>${formatInline(block.slice(4))}</h3>`);
      continue;
    }
    if (block.startsWith('## ')) {
      parts.push(`<h2>${formatInline(block.slice(3))}</h2>`);
      continue;
    }
    if (block.startsWith('# ')) {
      parts.push(`<h1>${formatInline(block.slice(2))}</h1>`);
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
