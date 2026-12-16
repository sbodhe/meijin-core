const BASE = '';

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, options);
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      detail = body.detail || detail;
    } catch {
      // ignore parse error
    }
    throw new Error(detail);
  }
  return res.json();
}

export const api = {
  overview: () => request('/api/overview'),
  contract: () => request('/api/contract'),
  banPhrase: (phrase) =>
    request('/api/contract/ban-phrase', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ phrase }),
    }),
  lint: (text) =>
    request('/api/lint', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    }),
  polish: (text, mode = 'deterministic') =>
    request('/api/polish', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, mode }),
    }),
  revise: (text, comments) =>
    request('/api/revise', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, comments }),
    }),
  listIdeas: () => request('/api/ideas'),
  createIdea: (payload) =>
    request('/api/ideas', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updateIdea: (id, payload) =>
    request(`/api/ideas/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteIdea: (id) => request(`/api/ideas/${id}`, { method: 'DELETE' }),
  transcribeVoiceNote: async (blob, title = 'Voice Note') => {
    const form = new FormData();
    form.append('audio', blob, 'voice-note.webm');
    return request(`/api/ideas/transcribe?title=${encodeURIComponent(title)}`, {
      method: 'POST',
      body: form,
    });
  },
  listDrafts: () => request('/api/drafts'),
  getDraft: (filename) => request(`/api/drafts/${encodeURIComponent(filename)}`),
  saveDraft: (filename, content) =>
    request(`/api/drafts/${encodeURIComponent(filename)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content }),
    }),
  publishDraft: (filename, content) =>
    request(`/api/drafts/${encodeURIComponent(filename)}/publish`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content }),
    }),
  compileDraft: (filename, payload) =>
    request(`/api/drafts/${encodeURIComponent(filename)}/compile`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  getStances: (q = '') =>
    request(q ? `/api/stances?q=${encodeURIComponent(q)}` : '/api/stances'),
  getTelemetry: () => request('/api/telemetry'),
  listImages: () => request('/api/images'),
  generateImage: (payload) =>
    request('/api/images/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  listFeeds: () => request('/api/feeds'),
  addFeed: (payload) =>
    request('/api/feeds', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteFeed: (id) => request(`/api/feeds/${id}`, { method: 'DELETE' }),
  fetchFeedArticles: () => request('/api/feeds/articles'),
  harvestArticle: (payload) =>
    request('/api/feeds/harvest', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  getCommunities: () => request('/api/communities'),
  saveAuthorBio: (author_bio) =>
    request('/api/settings/author-bio', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ author_bio }),
    }),
  getInspirationPicks: ({ focus = 'auto', communityId = '' } = {}) => {
    const params = new URLSearchParams();
    if (focus) params.set('focus', focus);
    if (communityId) params.set('community_id', communityId);
    return request(`/api/communities/inspiration-picks?${params.toString()}`);
  },
  createCommunity: (payload) =>
    request('/api/communities', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteCommunity: (id) => request(`/api/communities/${id}`, { method: 'DELETE' }),
  logCommunityShare: (id, payload) =>
    request(`/api/communities/${id}/log-share`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  draftCommunityBlurb: (payload) =>
    request('/api/communities/draft-blurb', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  createRelationship: (payload) =>
    request('/api/relationships', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteRelationship: (id) => request(`/api/relationships/${id}`, { method: 'DELETE' }),
  engageRelationship: (id, payload) =>
    request(`/api/relationships/${id}/engage`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
};
