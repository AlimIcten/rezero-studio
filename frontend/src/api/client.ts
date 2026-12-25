export interface User {
  id: number
  username: string
  display_name: string
  role: 'admin' | 'translator'
  is_active: boolean
  preferred_theme: 'emilia' | 'rem' | 'beatrice' | 'subaru'
  use_personal_keys_first: boolean
  created_at: string
}

export interface ChapterSummary {
  id: number
  arc_number: number | null
  chapter_key: string
  source_url: string
  source_title_jp: string
  title_tr: string
  status: 'draft' | 'translating' | 'translated' | 'in_review' | 'ready' | 'published'
  translation_progress: number
  total_paragraphs: number
  dialogue_total: number
  dialogue_approved: number
  translator_name: string | null
  locked_by_name: string | null
  locked_by: number | null
  wp_post_id: number | null
  wp_post_url: string | null
  is_running: boolean
  last_error?: string
  recent_logs?: string[]
  created_at: string
  updated_at: string
}

export interface GlossaryMatch {
  term_id: number
  jp: string
  tr: string
  category: string
  status: string
  match_type: string
}

export interface SpeakerSuggestion {
  speaker: string
  confidence: number
  reason: string
}

export interface ChapterBlock {
  id: number
  chapter_id: number
  position: number
  block_type: 'paragraph' | 'scene_break' | 'image' | 'translator_note'
  source_jp: string
  translated_tr: string
  is_dialogue: boolean
  speaker_name: string
  speaker_status: 'none' | 'pending' | 'approved' | 'rejected'
  speaker_suggestion: SpeakerSuggestion | null
  glossary_matches: GlossaryMatch[]
  image_url: string
  image_local_path: string
  image_credit_url: string
  image_credit_label: string
  image_alt: string
  note_style: 'inline' | 'footer'
  version: number
  updated_by: number | null
  updated_at: string | null
}

export interface RevisionItem {
  id: number
  block_id: number | null
  user_name: string
  action: string
  old_text: string
  new_text: string
  old_speaker: string
  new_speaker: string
  created_at: string
}

export interface GlossaryTerm {
  id: number
  jp_term: string
  tr_term: string
  category: string
  status: 'unverified' | 'verified' | 'edited'
  notes: string
  source: string
  updated_by: number | null
  updated_at: string | null
}

export class ApiError extends Error {
  status: number
  detail: unknown
  constructor(status: number, message: string, detail?: unknown) {
    super(message)
    this.status = status
    this.detail = detail
  }
}

export async function copyToClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {
    // fall through to execCommand fallback for plain HTTP self-hosted LAN
  }
  try {
    const ta = document.createElement('textarea')
    ta.value = text
    ta.style.position = 'fixed'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.focus()
    ta.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(ta)
    return ok
  } catch {
    return false
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {})
  headers.set('X-Requested-With', 'XMLHttpRequest')
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const resp = await fetch(path, { ...init, headers, credentials: 'include' })
  if (!resp.ok) {
    let payload: any = null
    try {
      payload = await resp.json()
    } catch {
      payload = { detail: resp.statusText }
    }
    const msg =
      typeof payload?.detail === 'string'
        ? payload.detail
        : payload?.detail?.message || `İstek başarısız (${resp.status})`
    throw new ApiError(resp.status, msg, payload?.detail)
  }
  return (await resp.json()) as T
}

export const api = {
  // Auth
  authStatus: () => request<{ needs_setup: boolean }>('/api/auth/status'),
  setup: (body: { username: string; display_name: string; password: string }) =>
    request<{ user: User }>('/api/auth/setup', { method: 'POST', body: JSON.stringify(body) }),
  login: (body: { username: string; password: string }) =>
    request<{ user: User }>('/api/auth/login', { method: 'POST', body: JSON.stringify(body) }),
  registerInvite: (body: { token: string; username: string; display_name: string; password: string }) =>
    request<{ user: User }>('/api/auth/register-invite', { method: 'POST', body: JSON.stringify(body) }),
  logout: () => request<{ ok: boolean }>('/api/auth/logout', { method: 'POST' }),
  me: () => request<User>('/api/auth/me'),
  updateProfile: (
    body: Partial<{
      display_name: string
      preferred_theme: string
      use_personal_keys_first: boolean
      current_password: string
      new_password: string
    }>
  ) =>
    request<User>('/api/auth/me', { method: 'PATCH', body: JSON.stringify(body) }),

  // Users & invites
  listUsers: () => request<User[]>('/api/users'),
  updateUserRole: (id: number, body: { role?: string; is_active?: boolean }) =>
    request<User>(`/api/users/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  createInvite: (body: { role: string; expires_hours: number }) =>
    request<{ id: number; role: string; token: string; expires_at: string }>('/api/users/invites', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  listInvites: () => request<Array<{ id: number; role: string; expires_at: string; used: boolean }>>('/api/users/invites'),

  // Keys & Models
  listApiKeys: () =>
    request<
      Array<{
        id: number
        scope: 'shared' | 'personal'
        label: string
        key_masked: string
        is_active: boolean
        rpm_limit: number
      }>
    >('/api/api-keys'),
  addApiKey: (body: { scope: 'shared' | 'personal'; label: string; api_key: string; rpm_limit?: number }) =>
    request('/api/api-keys', { method: 'POST', body: JSON.stringify(body) }),
  deleteApiKey: (id: number) => request(`/api/api-keys/${id}`, { method: 'DELETE' }),
  listModels: () =>
    request<Array<{ id: number; model_name: string; priority: number; rpm_limit: number; is_enabled: boolean }>>(
      '/api/models'
    ),
  upsertModel: (body: { model_name: string; priority: number; rpm_limit: number; is_enabled: boolean }) =>
    request('/api/models', { method: 'POST', body: JSON.stringify(body) }),
  deleteModel: (id: number) => request(`/api/models/${id}`, { method: 'DELETE' }),
  resetModels: () =>
    request<Array<{ id: number; model_name: string; priority: number; rpm_limit: number; is_enabled: boolean }>>(
      '/api/models/reset',
      { method: 'POST' }
    ),
  discoverModels: () =>
    request<{
      models: Array<{ id: number; model_name: string; priority: number; rpm_limit: number; is_enabled: boolean }>
      probed_count: number
      selected_count: number
    }>('/api/models/discover', { method: 'POST' }),
  getTranslationSettings: () =>
    request<{
      batch_chars: number
      batch_size: number
      speaker_window_size: number
      thinking_mode: 'minimal' | 'low' | 'default'
    }>('/api/settings/translation'),
  saveTranslationSettings: (body: {
    batch_chars: number
    batch_size: number
    speaker_window_size: number
    thinking_mode: 'minimal' | 'low' | 'default'
  }) =>
    request('/api/settings/translation', { method: 'PUT', body: JSON.stringify(body) }),

  // Chapters & Translation
  listChapters: (status = 'all') => request<ChapterSummary[]>(`/api/chapters?status=${encodeURIComponent(status)}`),
  checkDuplicateChapter: (params: { arc_number?: number | null; chapter_key?: string; source_url?: string }) => {
    const qs = new URLSearchParams()
    if (params.arc_number !== undefined && params.arc_number !== null) qs.set('arc_number', String(params.arc_number))
    if (params.chapter_key) qs.set('chapter_key', params.chapter_key)
    if (params.source_url) qs.set('source_url', params.source_url)
    return request<ChapterSummary[]>(`/api/chapters/check-duplicate?${qs.toString()}`)
  },
  getChapter: (id: number) => request<ChapterSummary>(`/api/chapters/${id}`),
  createChapter: (body: {
    arc_number: number | null
    chapter_key: string
    source_title_jp?: string
    title_tr?: string
    raw_jp_text: string
  }) => request<ChapterSummary>('/api/chapters', { method: 'POST', body: JSON.stringify(body) }),
  fetchSyosetu: (body: { url: string; arc_number: number | null; chapter_key?: string }) =>
    request<ChapterSummary>('/api/chapters/fetch-syosetu', { method: 'POST', body: JSON.stringify(body) }),
  fetchByArc: (body: { arc_number: number; chapter_key: string; force_refresh?: boolean }) =>
    request<ChapterSummary>('/api/chapters/fetch-by-arc', { method: 'POST', body: JSON.stringify(body) }),
  getSyosetuArcs: () => request<Array<{ arc_number: number; title: string }>>('/api/syosetu/arcs'),
  getSyosetuArcChapters: (arcNumber: number, refresh = false) =>
    request<
      Array<{
        index: number
        arc_number: number
        chapter_key: string
        title_jp: string
        url: string
        is_interlude: boolean
        update_date: string
      }>
    >(`/api/syosetu/arc/${arcNumber}?refresh=${refresh ? 'true' : 'false'}`),
  getSyosetuToc: (page = 1) =>
    request<Array<{ chapter_index: string; title_jp: string; url: string }>>(`/api/syosetu/toc?page=${page}`),
  updateChapter: (id: number, body: Partial<{ title_tr: string; status: string; arc_number: number | null; chapter_key: string }>) =>
    request<ChapterSummary>(`/api/chapters/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  deleteChapter: (id: number) => request(`/api/chapters/${id}`, { method: 'DELETE' }),
  startTranslate: (id: number, key_mode = 'auto') =>
    request(`/api/chapters/${id}/translate`, { method: 'POST', body: JSON.stringify({ key_mode, sync: false }) }),
  cancelTranslate: (id: number) => request(`/api/chapters/${id}/cancel`, { method: 'POST' }),

  // Editor
  listBlocks: (chapterId: number) => request<ChapterBlock[]>(`/api/chapters/${chapterId}/blocks`),
  updateBlock: (blockId: number, body: Record<string, unknown>) =>
    request<ChapterBlock>(`/api/blocks/${blockId}`, { method: 'PATCH', body: JSON.stringify(body) }),
  insertBlock: (chapterId: number, body: Record<string, unknown>) =>
    request<ChapterBlock>(`/api/chapters/${chapterId}/blocks`, { method: 'POST', body: JSON.stringify(body) }),
  deleteBlock: (blockId: number) => request(`/api/blocks/${blockId}`, { method: 'DELETE' }),
  lockHeartbeat: (chapterId: number) =>
    request<{ locked: boolean; locked_by_other: boolean; locked_by_name: string }>(`/api/chapters/${chapterId}/lock`, {
      method: 'POST',
    }),
  releaseLock: (chapterId: number) =>
    request<{ released: boolean }>(`/api/chapters/${chapterId}/lock`, { method: 'DELETE' }),
  listRevisions: (chapterId: number) => request<RevisionItem[]>(`/api/chapters/${chapterId}/revisions`),
  restoreRevision: (revId: number) => request<ChapterBlock>(`/api/revisions/${revId}/restore`, { method: 'POST' }),
  uploadImage: (chapterId: number, file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return request<{ filename: string; preview_url: string; size: number }>(`/api/chapters/${chapterId}/uploads`, {
      method: 'POST',
      body: fd,
    })
  },
  suggestSpeakers: (chapterId: number, key_mode = 'auto') =>
    request<{ suggested_count: number }>(`/api/chapters/${chapterId}/suggest-speakers`, {
      method: 'POST',
      body: JSON.stringify({ key_mode }),
    }),
  speakerAction: (blockId: number, body: { action: 'approve' | 'change' | 'reject'; speaker_name?: string }) =>
    request<ChapterBlock>(`/api/blocks/${blockId}/speaker`, { method: 'POST', body: JSON.stringify(body) }),

  // Glossary
  listGlossary: (params: { q?: string; status?: string; category?: string; page?: number; page_size?: number }) => {
    const sp = new URLSearchParams()
    if (params.q) sp.set('q', params.q)
    if (params.status) sp.set('status', params.status)
    if (params.category) sp.set('category', params.category)
    if (params.page) sp.set('page', String(params.page))
    if (params.page_size) sp.set('page_size', String(params.page_size))
    return request<{
      items: GlossaryTerm[]
      total: number
      page: number
      page_size: number
      categories: string[]
      counts: { total: number; unverified: number; verified: number; edited: number }
    }>(`/api/glossary?${sp.toString()}`)
  },
  createGlossaryTerm: (body: { jp_term: string; tr_term: string; category: string; notes?: string }) =>
    request<GlossaryTerm>('/api/glossary', { method: 'POST', body: JSON.stringify(body) }),
  verifyGlossaryTerm: (id: number) => request<GlossaryTerm>(`/api/glossary/${id}/verify`, { method: 'POST' }),
  updateGlossaryTerm: (
    id: number,
    body: { tr_term?: string; category?: string; status?: string; notes?: string; apply_to_chapter_id?: number }
  ) => request<{ term: GlossaryTerm; updated_blocks: number }>(`/api/glossary/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  deleteGlossaryTerm: (id: number) => request(`/api/glossary/${id}`, { method: 'DELETE' }),
  exportGlossary: () => request<{ total: number; terms: Record<string, Record<string, string>> }>('/api/glossary/export'),

  // Publish & WP
  exportGutenberg: (chapterId: number) =>
    request<{ title: string; html: string; local_images_warning: Array<{ block_id: number; filename: string; placeholder: string }> }>(
      `/api/chapters/${chapterId}/export/gutenberg`
    ),
  pushWordPress: (chapterId: number) =>
    request<{ wp_post_id: number; wp_post_url: string; uploaded_media_count: number }>(
      `/api/chapters/${chapterId}/publish/wordpress`,
      { method: 'POST' }
    ),
  getWordPressSettings: () =>
    request<{ configured: boolean; site_url: string; username: string; has_app_password: boolean }>(
      '/api/settings/wordpress'
    ),
  saveWordPressSettings: (body: { site_url: string; username: string; app_password?: string }) =>
    request('/api/settings/wordpress', { method: 'PUT', body: JSON.stringify(body) }),
}
