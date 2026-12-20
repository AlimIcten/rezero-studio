import React, { useEffect, useState } from 'react'
import {
  ArrowLeft,
  Check,
  Code,
  Copy,
  Download,
  History,
  Image as ImageIcon,
  Languages,
  MessageSquarePlus,
  Minus,
  Pencil,
  Play,
  Plus,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  Trash2,
  X,
} from 'lucide-react'
import { api, ApiError, ChapterBlock, ChapterSummary, copyToClipboard, GlossaryMatch, RevisionItem } from '../api/client'
import { useAuth } from '../context/AuthContext'

interface EditorPageProps {
  chapterId: number
  onBack: () => void
}

function safeHttpUrl(url: string): string {
  const raw = (url || '').trim()
  if (!raw) return ''
  try {
    const parsed = new URL(raw)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? raw : ''
  } catch {
    return ''
  }
}

const ACTION_LABELS_TR: Record<string, string> = {
  edit_text: 'Metin düzenlendi',
  approve_speaker: 'Konuşmacı onaylandı',
  change_speaker: 'Konuşmacı değiştirildi',
  reject_speaker: 'Konuşmacı reddedildi',
  insert_block: 'Blok eklendi',
  delete_block: 'Blok silindi',
  restore: 'Geri alındı',
}

function highlightGlossaryInLeaf(
  text: string,
  uniqueTerms: GlossaryMatch[],
  onClickTerm: (m: GlossaryMatch) => void,
  keyPrefix: string
): React.ReactNode {
  if (!text || uniqueTerms.length === 0) return text
  // Separate normal words (need leading boundary) vs hyphen/punctuation-leading suffixes like "-tan"
  const partsRe = uniqueTerms.map((t) => {
    const esc = t.tr.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
    const startsAlphaNum = /^[\p{L}\p{N}]/u.test(t.tr)
    return startsAlphaNum ? `(?<![\\p{L}\\p{N}_])${esc}(?![\\p{L}\\p{N}_])` : `${esc}(?![\\p{L}\\p{N}_])`
  })
  const regex = new RegExp(`(${partsRe.join('|')})`, 'gu')
  const pieces = text.split(regex)
  return pieces.map((part, idx) => {
    const matched = uniqueTerms.find((t) => t.tr === part)
    if (matched) {
      return (
        <span
          key={`${keyPrefix}-${idx}`}
          onClick={(e) => {
            e.stopPropagation()
            onClickTerm(matched)
          }}
          title={`${matched.jp} → ${matched.tr}`}
          className={`glossary-chip ${matched.status === 'verified' ? 'verified' : ''}`}
        >
          {part}
        </span>
      )
    }
    return <React.Fragment key={`${keyPrefix}-${idx}`}>{part}</React.Fragment>
  })
}

function renderFormattedText(
  text: string,
  matches: GlossaryMatch[],
  onClickTerm: (m: GlossaryMatch) => void
): React.ReactNode {
  if (!text) return <span style={{ color: 'var(--text-muted)' }}>(Çevrilmemiş paragraf — düzenlemek için tıklayın)</span>

  const uniqueTerms = Array.from(
    new Map(matches.filter((m) => m.tr && m.tr.length >= 2).map((m) => [m.tr, m])).values()
  ).sort((a, b) => b.tr.length - a.tr.length)

  // Parse Markdown FIRST, then highlight glossary inside leaf text nodes so *Emilia-tan* never breaks
  const tokens = text.split(/(\*\*\*.*?\*\*\*|\*\*.*?\*\*|__.*?__|\*.*?\*)/g)
  return tokens.map((tok, i) => {
    if (tok.startsWith('***') && tok.endsWith('***') && tok.length > 6) {
      return (
        <strong key={i}>
          <em>{highlightGlossaryInLeaf(tok.slice(3, -3), uniqueTerms, onClickTerm, `bi-${i}`)}</em>
        </strong>
      )
    }
    if (tok.startsWith('**') && tok.endsWith('**') && tok.length > 4) {
      return <strong key={i}>{highlightGlossaryInLeaf(tok.slice(2, -2), uniqueTerms, onClickTerm, `b-${i}`)}</strong>
    }
    if (tok.startsWith('__') && tok.endsWith('__') && tok.length > 4) {
      return <u key={i}>{highlightGlossaryInLeaf(tok.slice(2, -2), uniqueTerms, onClickTerm, `u-${i}`)}</u>
    }
    if (tok.startsWith('*') && tok.endsWith('*') && tok.length > 2) {
      return <em key={i}>{highlightGlossaryInLeaf(tok.slice(1, -1), uniqueTerms, onClickTerm, `i-${i}`)}</em>
    }
    return <React.Fragment key={i}>{highlightGlossaryInLeaf(tok, uniqueTerms, onClickTerm, `t-${i}`)}</React.Fragment>
  })
}

export function EditorPage({ chapterId, onBack }: EditorPageProps) {
  const { user } = useAuth()
  const [chapter, setChapter] = useState<ChapterSummary | null>(null)
  const [blocks, setBlocks] = useState<ChapterBlock[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [showJp, setShowJp] = useState(false)
  const [lockWarning, setLockWarning] = useState('')
  const [notice, setNotice] = useState('')

  // Editable chapter title
  const [editingTitle, setEditingTitle] = useState(false)
  const [titleDraft, setTitleDraft] = useState('')

  // Inline block editing
  const [editingBlockId, setEditingBlockId] = useState<number | null>(null)
  const [draftText, setDraftText] = useState('')
  const [conflictState, setConflictState] = useState<{
    blockId: number
    localText: string
    serverBlock: ChapterBlock
  } | null>(null)

  // Speaker detail / edit popover
  const [speakerPopoverBlock, setSpeakerPopoverBlock] = useState<ChapterBlock | null>(null)
  const [speakerInput, setSpeakerInput] = useState('')

  // Minimal between-block "+" menu ('top' means before block 1)
  const [openInsertMenuAfter, setOpenInsertMenuAfter] = useState<number | 'top' | null>(null)

  // Glossary popover
  const [activeTerm, setActiveTerm] = useState<{ match: GlossaryMatch; newTr: string } | null>(null)

  // Insert image modal ('top' means after_block_id = null)
  const [insertImageAfter, setInsertImageAfter] = useState<number | 'top' | null>(null)
  const [imgUrl, setImgUrl] = useState('')
  const [imgLocalPath, setImgLocalPath] = useState('')
  const [imgCreditUrl, setImgCreditUrl] = useState('')
  const [imgCreditLabel, setImgCreditLabel] = useState('Görsel Sahibi')
  const [imgAlt, setImgAlt] = useState('')

  // Insert note modal
  const [insertNoteAfter, setInsertNoteAfter] = useState<number | 'top' | null>(null)
  const [noteText, setNoteText] = useState('')
  const [noteStyle, setNoteStyle] = useState<'inline' | 'footer'>('inline')

  // History drawer & Export modal
  const [showHistory, setShowHistory] = useState(false)
  const [revisions, setRevisions] = useState<RevisionItem[]>([])
  const [exportData, setExportData] = useState<{
    title: string
    html: string
    local_images_warning: Array<{ block_id: number; filename: string; placeholder: string }>
  } | null>(null)
  const [exportNotice, setExportNotice] = useState('')
  const [wpBusy, setWpBusy] = useState(false)
  const [wpConfigured, setWpConfigured] = useState(false)
  const [aiBusy, setAiBusy] = useState(false)
  const [translating, setTranslating] = useState(false)

  const loadAll = async (silent = false) => {
    if (!silent) {
      setLoading(true)
      setLoadError('')
    }
    try {
      const [ch, blks, wp] = await Promise.all([
        api.getChapter(chapterId),
        api.listBlocks(chapterId),
        api.getWordPressSettings(),
      ])
      setChapter(ch)
      setBlocks(blks)
      setWpConfigured(wp.configured)
      setTranslating(ch.is_running)
      if (ch.last_error && !silent) setNotice(`Çeviri hatası: ${ch.last_error}`)
    } catch (err: any) {
      if (!silent) setLoadError(err?.message || 'Bölüm yüklenemedi.')
    } finally {
      if (!silent) setLoading(false)
    }
  }

  useEffect(() => {
    if (!translating) return
    const t = window.setInterval(() => {
      loadAll(true)
    }, 2500)
    return () => window.clearInterval(t)
  }, [translating, chapterId])

  useEffect(() => {
    loadAll()
    const pulse = async () => {
      try {
        const res = await api.lockHeartbeat(chapterId)
        setLockWarning(res.locked_by_other ? `Bu bölümü şu an ${res.locked_by_name} düzenliyor.` : '')
      } catch {
        // ignore
      }
    }
    pulse()
    const timer = setInterval(pulse, 45000)
    return () => {
      clearInterval(timer)
      api.releaseLock(chapterId).catch(() => {})
    }
  }, [chapterId])

  const saveBlockText = async (blk: ChapterBlock) => {
    try {
      const updated = await api.updateBlock(blk.id, { translated_tr: draftText, version: blk.version })
      setBlocks((prev) => prev.map((b) => (b.id === blk.id ? updated : b)))
      setEditingBlockId(null)
      setConflictState(null)
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        const current = (err.detail as any)?.current as ChapterBlock | undefined
        if (current) {
          setConflictState({ blockId: blk.id, localText: draftText, serverBlock: current })
        } else {
          setNotice('Çakışma: Bu paragraf başka biri tarafından değiştirildi.')
          setEditingBlockId(null)
          loadAll()
        }
      } else {
        setNotice((err as Error)?.message || 'Kaydedilemedi.')
      }
    }
  }

  const handleSpeakerAction = async (
    blk: ChapterBlock,
    action: 'approve' | 'change' | 'reject',
    speakerName?: string
  ) => {
    const updated = await api.speakerAction(blk.id, { action, speaker_name: speakerName })
    setBlocks((prev) => prev.map((b) => (b.id === blk.id ? updated : b)))
    setSpeakerPopoverBlock(null)
    setSpeakerInput('')
  }

  const handleSuggestSpeakers = async () => {
    setAiBusy(true)
    setNotice('')
    try {
      const res = await api.suggestSpeakers(chapterId)
      setNotice(`${res.suggested_count} konuşma satırı için AI önerisi üretildi. Sol kenardan tek tek onaylayabilirsiniz.`)
      await loadAll(true)
    } catch (err: any) {
      setNotice(err?.message || 'Konuşmacı önerisi alınamadı.')
    } finally {
      setAiBusy(false)
    }
  }

  const handleInsertSceneBreak = async (afterId: number | 'top') => {
    setOpenInsertMenuAfter(null)
    await api.insertBlock(chapterId, {
      after_block_id: afterId === 'top' ? null : afterId,
      block_type: 'scene_break',
    })
    loadAll(true)
  }

  const closeImageModal = () => {
    setInsertImageAfter(null)
    setImgUrl('')
    setImgLocalPath('')
    setImgCreditUrl('')
    setImgCreditLabel('Görsel Sahibi')
    setImgAlt('')
  }

  const handleInsertImageSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (insertImageAfter === null) return
    if (!imgUrl.trim() && !imgLocalPath.trim()) {
      setNotice('Lütfen bir görsel dosyası yükleyin veya URL girin.')
      return
    }
    try {
      await api.insertBlock(chapterId, {
        after_block_id: insertImageAfter === 'top' ? null : insertImageAfter,
        block_type: 'image',
        image_url: imgUrl,
        image_local_path: imgLocalPath,
        image_credit_url: imgCreditUrl,
        image_credit_label: imgCreditLabel || 'Görsel Sahibi',
        image_alt: imgAlt,
      })
      closeImageModal()
      loadAll(true)
    } catch (err: any) {
      setNotice(err?.message || 'Görsel eklenemedi.')
    }
  }

  const closeNoteModal = () => {
    setInsertNoteAfter(null)
    setNoteText('')
    setNoteStyle('inline')
  }

  const handleInsertNoteSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (insertNoteAfter === null || !noteText.trim()) return
    try {
      await api.insertBlock(chapterId, {
        after_block_id: insertNoteAfter === 'top' ? null : insertNoteAfter,
        block_type: 'translator_note',
        translated_tr: noteText.trim(),
        note_style: noteStyle,
      })
      closeNoteModal()
      loadAll(true)
    } catch (err: any) {
      setNotice(err?.message || 'Not eklenemedi.')
    }
  }

  const openHistory = async () => {
    setRevisions(await api.listRevisions(chapterId))
    setShowHistory(true)
  }

  const openExport = async () => {
    setExportNotice('')
    setExportData(await api.exportGutenberg(chapterId))
  }

  const handlePushWp = async () => {
    if (wpBusy) return
    setWpBusy(true)
    setExportNotice('')
    try {
      const res = await api.pushWordPress(chapterId)
      setExportNotice(`WordPress Taslak #${res.wp_post_id} kaydedildi (${res.uploaded_media_count} görsel yüklendi).`)
      setExportData(await api.exportGutenberg(chapterId))
      loadAll(true)
    } catch (err: any) {
      setExportNotice(err?.message || 'WordPress gönderimi başarısız.')
    } finally {
      setWpBusy(false)
    }
  }

  const knownSpeakers = Array.from(
    new Set(
      blocks
        .map((b) => b.speaker_name || b.speaker_suggestion?.speaker || '')
        .filter((s) => s && s !== '???')
    )
  )

  if (loadError) {
    return (
      <div className="max-w-md mx-auto p-8 text-center space-y-3">
        <div className="text-sm" style={{ color: 'var(--danger)' }}>{loadError}</div>
        <button onClick={onBack} className="studio-btn studio-btn-soft text-xs">← Bölümlere Dön</button>
      </div>
    )
  }

  if (loading || !chapter) {
    return (
      <div className="p-8 text-center text-sm" style={{ color: 'var(--text-muted)' }}>
        Bölüm yükleniyor...
      </div>
    )
  }

  const isStatusLockedForTranslator =
    user?.role === 'translator' && (chapter.status === 'ready' || chapter.status === 'published')

  const dialogueCount = blocks.filter((b) => b.is_dialogue).length
  const approvedDialogueCount = blocks.filter((b) => b.is_dialogue && b.speaker_status === 'approved').length

  return (
    <div className="min-h-full" onClick={() => setOpenInsertMenuAfter(null)}>
      {/* Minimal Sticky Top Toolbar */}
      <div
        className="sticky top-0 z-20 border-b px-3 md:px-6 py-2.5 flex flex-wrap items-center justify-between gap-2 backdrop-blur-sm"
        style={{ backgroundColor: 'color-mix(in srgb, var(--bg) 92%, transparent)', borderColor: 'var(--divider)' }}
      >
        <div className="flex items-center gap-2 min-w-0">
          <button onClick={onBack} className="studio-btn studio-btn-ghost p-1.5" title="Bölümlere Dön">
            <ArrowLeft size={16} />
          </button>
          <div className="min-w-0">
            <div className="text-sm font-semibold truncate">
              {chapter.title_tr || chapter.source_title_jp || `Bölüm ${chapter.chapter_key}`}
            </div>
            <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
              Çeviri: {chapter.translation_progress}/{chapter.total_paragraphs} · Konuşmacı: {approvedDialogueCount}/{dialogueCount}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <select
            className="studio-input w-auto py-1 text-xs"
            value={chapter.status}
            disabled={isStatusLockedForTranslator}
            onChange={async (e) => {
              try {
                const updated = await api.updateChapter(chapterId, { status: e.target.value })
                setChapter(updated)
              } catch (err: any) {
                setNotice(err?.message || 'Durum değiştirilemedi.')
              }
            }}
          >
            <option value="draft">Taslak</option>
            <option value="translated">Çevrildi</option>
            <option value="in_review">İncelemede</option>
            {(user?.role === 'admin' || user?.role === 'editor' || chapter.status === 'ready') && (
              <option value="ready">Yayına Hazır</option>
            )}
            {(user?.role === 'admin' || user?.role === 'editor' || chapter.status === 'published') && (
              <option value="published">Yayınlandı</option>
            )}
          </select>

          <button
            onClick={() => setShowJp((v) => !v)}
            className={`studio-btn text-xs py-1.5 ${showJp ? 'studio-btn-soft' : 'studio-btn-ghost'}`}
          >
            <Languages size={14} /> JP
          </button>

          {translating ? (
            <button
              onClick={async () => {
                await api.cancelTranslate(chapterId)
                setTranslating(false)
                loadAll(true)
              }}
              className="studio-btn studio-btn-danger text-xs py-1.5"
            >
              <Square size={13} /> Durdur ({chapter.translation_progress}/{chapter.total_paragraphs})
            </button>
          ) : (
            chapter.translation_progress < chapter.total_paragraphs && (
              <button
                onClick={async () => {
                  setNotice('')
                  try {
                    await api.startTranslate(chapterId, 'auto')
                    setTranslating(true)
                  } catch (err: any) {
                    setNotice(err?.message || 'Çeviri başlatılamadı.')
                  }
                }}
                className="studio-btn studio-btn-primary text-xs py-1.5"
              >
                <Play size={13} /> {chapter.translation_progress > 0 ? 'Devam Et' : 'Çevir'}
              </button>
            )
          )}

          <button
            onClick={handleSuggestSpeakers}
            disabled={aiBusy}
            className="studio-btn studio-btn-soft text-xs py-1.5"
          >
            <Sparkles size={14} /> {aiBusy ? 'Öneriliyor...' : 'Konuşmacı Öner'}
          </button>

          <button onClick={openHistory} className="studio-btn studio-btn-ghost text-xs py-1.5">
            <History size={14} /> Geçmiş
          </button>

          <button onClick={openExport} className="studio-btn studio-btn-primary text-xs py-1.5">
            <Code size={14} /> Çıktı
          </button>
        </div>
      </div>

      {/* Notices */}
      <div className="max-w-5xl mx-auto px-4 pt-3 space-y-2">
        {lockWarning && (
          <div className="p-2.5 rounded-lg text-xs" style={{ backgroundColor: 'var(--surface-alt)', color: 'var(--warning)' }}>
            {lockWarning}
          </div>
        )}
        {notice && (
          <div className="p-2.5 rounded-lg text-xs flex justify-between items-center" style={{ backgroundColor: 'var(--accent-soft)', color: 'var(--accent-soft-on)' }}>
            <span>{notice}</span>
            <button onClick={() => setNotice('')} className="cursor-pointer"><X size={14} /></button>
          </div>
        )}
      </div>

      {/* Seamless Reading Sheet with Left Margin Gutter for Speakers */}
      <div className="max-w-[1040px] mx-auto px-3 md:px-6 py-6">
        <div className="grid grid-cols-1 min-[960px]:grid-cols-[175px_minmax(0,750px)] gap-x-4">
          {/* Top Sheet Header aligned with reading column */}
          <div className="hidden min-[960px]:block" />
          <div
            className="group rounded-t-xl border-x border-t px-6 md:px-12 pt-8 pb-4 text-center"
            style={{ backgroundColor: 'var(--surface)', borderColor: 'var(--divider)' }}
          >
            {editingTitle ? (
              <div className="flex flex-wrap items-center justify-center gap-2 max-w-xl mx-auto">
                <input
                  className="studio-input text-center font-semibold"
                  value={titleDraft}
                  onChange={(e) => setTitleDraft(e.target.value)}
                  autoFocus
                />
                <button
                  onClick={async () => {
                    try {
                      const updated = await api.updateChapter(chapterId, { title_tr: titleDraft })
                      setChapter(updated)
                      setEditingTitle(false)
                    } catch (err: any) {
                      setNotice(err?.message || 'Başlık kaydedilemedi.')
                    }
                  }}
                  className="studio-btn studio-btn-primary text-xs py-1"
                >
                  Kaydet
                </button>
                <button onClick={() => setEditingTitle(false)} className="studio-btn studio-btn-ghost text-xs py-1">
                  İptal
                </button>
              </div>
            ) : (
              <div className="inline-flex items-center justify-center gap-2">
                <h1
                  onClick={() => {
                    setTitleDraft(chapter.title_tr || chapter.source_title_jp || '')
                    setEditingTitle(true)
                  }}
                  title="Başlığı düzenlemek için tıklayın"
                  className="text-xl md:text-2xl font-bold tracking-tight cursor-pointer hover:underline"
                >
                  {chapter.title_tr || chapter.source_title_jp || `Bölüm ${chapter.chapter_key}`}
                </h1>
                <button
                  onClick={() => {
                    setTitleDraft(chapter.title_tr || chapter.source_title_jp || '')
                    setEditingTitle(true)
                  }}
                  title="Başlığı Düzenle"
                  className="opacity-30 group-hover:opacity-100 p-1 rounded cursor-pointer"
                  style={{ color: 'var(--text-muted)' }}
                >
                  <Pencil size={14} />
                </button>
              </div>
            )}
            {chapter.source_title_jp && chapter.title_tr && (
              <div className="text-xs mt-1.5" style={{ color: 'var(--text-muted)' }}>
                {chapter.source_title_jp}
              </div>
            )}

            {/* Top insertion hairline (allows inserting cover image / opening note before block 1) */}
            <div className="relative h-5 mt-3 flex items-center justify-center">
              <div
                className={`w-full h-px transition-opacity ${
                  openInsertMenuAfter === 'top' ? 'opacity-60' : 'opacity-0 group-hover:opacity-35'
                }`}
                style={{ backgroundColor: 'var(--outline)' }}
              />
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  setOpenInsertMenuAfter(openInsertMenuAfter === 'top' ? null : 'top')
                }}
                title="Başa Blok Ekle (Kapak Görseli / Sahne Ayırıcı / Ç.N.)"
                className={`absolute w-5 h-5 rounded-full flex items-center justify-center border cursor-pointer transition-opacity ${
                  openInsertMenuAfter === 'top' ? 'opacity-100' : 'opacity-0 group-hover:opacity-90'
                }`}
                style={{
                  backgroundColor: 'var(--surface-alt)',
                  borderColor: 'var(--outline)',
                  color: 'var(--text-sub)',
                }}
              >
                <Plus size={12} />
              </button>
              {openInsertMenuAfter === 'top' && (
                <div
                  onClick={(e) => e.stopPropagation()}
                  className="absolute top-6 z-30 flex items-center gap-1 px-2 py-1 rounded-lg border shadow-lg text-xs"
                  style={{ backgroundColor: 'var(--surface-alt)', borderColor: 'var(--outline)' }}
                >
                  <button
                    onClick={() => {
                      setOpenInsertMenuAfter(null)
                      setInsertImageAfter('top')
                    }}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded hover:bg-white/10 cursor-pointer"
                  >
                    <ImageIcon size={12} /> Görsel
                  </button>
                  <button
                    onClick={() => handleInsertSceneBreak('top')}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded hover:bg-white/10 cursor-pointer"
                  >
                    <Minus size={12} /> Sahne Ayırıcı
                  </button>
                  <button
                    onClick={() => {
                      setOpenInsertMenuAfter(null)
                      setInsertNoteAfter('top')
                    }}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded hover:bg-white/10 cursor-pointer"
                  >
                    <MessageSquarePlus size={12} /> Ç.N.
                  </button>
                </div>
              )}
            </div>
          </div>

          {/* Continuous Flow of Blocks */}
          {blocks.map((blk, idx) => {
            const isLast = idx === blocks.length - 1
            const hasPendingSpeaker = blk.is_dialogue && blk.speaker_status === 'pending' && blk.speaker_suggestion
            const hasApprovedSpeaker = blk.speaker_status === 'approved' && Boolean(blk.speaker_name)

            return (
              <React.Fragment key={blk.id}>
                {/* LEFT OUTER MARGIN (GUTTER): Speaker controls outside reading alignment */}
                <div className="hidden min-[960px]:flex items-start justify-end pt-1 pr-1 select-none min-w-0">
                  {blk.block_type === 'paragraph' && hasPendingSpeaker && blk.speaker_suggestion && (
                    <div className="flex items-center gap-0.5 text-xs max-w-full">
                      <button
                        onClick={() => handleSpeakerAction(blk, 'approve')}
                        title="Onayla"
                        className="p-1 shrink-0 rounded hover:bg-white/10 cursor-pointer"
                        style={{ color: 'var(--success)' }}
                      >
                        <Check size={14} strokeWidth={2.5} />
                      </button>
                      <button
                        onClick={() => handleSpeakerAction(blk, 'reject')}
                        title="Reddet"
                        className="p-1 shrink-0 rounded hover:bg-white/10 cursor-pointer"
                        style={{ color: 'var(--danger)' }}
                      >
                        <X size={14} strokeWidth={2.5} />
                      </button>
                      <button
                        onClick={() => {
                          setSpeakerPopoverBlock(blk)
                          setSpeakerInput(blk.speaker_suggestion?.speaker || '')
                        }}
                        title="Düzenle / Detay"
                        className="p-1 shrink-0 rounded hover:bg-white/10 cursor-pointer"
                        style={{ color: 'var(--text-sub)' }}
                      >
                        <Pencil size={13} />
                      </button>
                      <button
                        onClick={() => {
                          setSpeakerPopoverBlock(blk)
                          setSpeakerInput(blk.speaker_suggestion?.speaker || '')
                        }}
                        title={`${blk.speaker_suggestion.speaker} (%${Math.round(blk.speaker_suggestion.confidence * 100)}) — ${blk.speaker_suggestion.reason || 'Detay için tıkla'}`}
                        className="text-xs font-semibold truncate max-w-[88px] cursor-pointer hover:underline"
                        style={{ color: 'var(--text)' }}
                      >
                        {blk.speaker_suggestion.speaker}
                      </button>
                    </div>
                  )}

                  {blk.block_type === 'paragraph' && !hasPendingSpeaker && (blk.is_dialogue || hasApprovedSpeaker) && (
                    <button
                      onClick={() => {
                        setSpeakerPopoverBlock(blk)
                        setSpeakerInput(blk.speaker_name || '')
                      }}
                      title={hasApprovedSpeaker ? `Konuşmacı: ${blk.speaker_name} (Düzenle)` : 'Konuşmacı Ekle'}
                      className="opacity-25 hover:opacity-100 transition-opacity p-1 rounded cursor-pointer flex items-center gap-1 text-[11px]"
                      style={{ color: 'var(--text-muted)' }}
                    >
                      <Pencil size={12} />
                      {!hasApprovedSpeaker && <span>Konuşmacı</span>}
                    </button>
                  )}
                </div>

                {/* RIGHT READING COLUMN: Seamless, box-free reading sheet */}
                <div
                  className={`group relative border-x px-6 md:px-12 ${
                    isLast ? 'rounded-b-xl border-b pb-10' : ''
                  }`}
                  style={{ backgroundColor: 'var(--surface)', borderColor: 'var(--divider)' }}
                >
                  {/* Mobile compact speaker bar (only on small screens where gutter is hidden) */}
                  {blk.block_type === 'paragraph' && hasPendingSpeaker && blk.speaker_suggestion && (
                    <div className="min-[960px]:hidden flex items-center gap-1.5 mb-1 text-xs">
                      <button
                        onClick={() => handleSpeakerAction(blk, 'approve')}
                        className="p-1 rounded"
                        style={{ color: 'var(--success)' }}
                      >
                        <Check size={14} />
                      </button>
                      <button
                        onClick={() => handleSpeakerAction(blk, 'reject')}
                        className="p-1 rounded"
                        style={{ color: 'var(--danger)' }}
                      >
                        <X size={14} />
                      </button>
                      <button
                        onClick={() => {
                          setSpeakerPopoverBlock(blk)
                          setSpeakerInput(blk.speaker_suggestion?.speaker || '')
                        }}
                        className="p-1 rounded"
                        style={{ color: 'var(--text-sub)' }}
                      >
                        <Pencil size={12} />
                      </button>
                      <button
                        onClick={() => {
                          setSpeakerPopoverBlock(blk)
                          setSpeakerInput(blk.speaker_suggestion?.speaker || '')
                        }}
                        className="font-semibold text-xs"
                        style={{ color: 'var(--text)' }}
                      >
                        {blk.speaker_suggestion.speaker}
                      </button>
                    </div>
                  )}

                  {/* Block Content */}
                  {blk.block_type === 'scene_break' ? (
                    <div className="relative py-4 text-center">
                      <span className="tracking-widest text-sm" style={{ color: 'var(--text-muted)' }}>
                        △▼△▼△▼△
                      </span>
                      <button
                        onClick={async () => {
                          await api.deleteBlock(blk.id)
                          loadAll(true)
                        }}
                        title="Sahne ayırıcıyı sil"
                        className="opacity-0 group-hover:opacity-100 transition-opacity absolute right-0 top-1/2 -translate-y-1/2 p-1 rounded cursor-pointer"
                        style={{ color: 'var(--text-muted)' }}
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  ) : blk.block_type === 'image' ? (
                    <div className="relative py-4 flex flex-col items-center gap-1.5">
                      {(safeHttpUrl(blk.image_url) || blk.image_local_path) && (
                        <img
                          src={safeHttpUrl(blk.image_url) || `/api/uploads/${encodeURIComponent(blk.image_local_path)}`}
                          alt={blk.image_alt}
                          className="max-h-96 rounded-lg object-contain"
                        />
                      )}
                      {safeHttpUrl(blk.image_credit_url) && (
                        <a
                          href={safeHttpUrl(blk.image_credit_url)}
                          target="_blank"
                          rel="noreferrer"
                          className="text-xs underline"
                          style={{ color: 'var(--text-sub)' }}
                        >
                          {blk.image_credit_label || 'Görsel Sahibi'}
                        </a>
                      )}
                      <button
                        onClick={async () => {
                          await api.deleteBlock(blk.id)
                          loadAll(true)
                        }}
                        title="Görseli sil"
                        className="opacity-0 group-hover:opacity-100 transition-opacity absolute right-0 top-4 p-1 rounded cursor-pointer"
                        style={{ color: 'var(--text-muted)' }}
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  ) : blk.block_type === 'translator_note' ? (
                    <div className="relative py-2 flex items-start justify-between gap-2">
                      <p className="reader-prose italic text-sm" style={{ color: 'var(--secondary)' }}>
                        {blk.note_style === 'footer' ? `# ${blk.translated_tr}` : `(Ç.N: ${blk.translated_tr})`}
                      </p>
                      <button
                        onClick={async () => {
                          await api.deleteBlock(blk.id)
                          loadAll(true)
                        }}
                        title="Notu sil"
                        className="opacity-0 group-hover:opacity-100 transition-opacity p-1 rounded cursor-pointer"
                        style={{ color: 'var(--text-muted)' }}
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  ) : (
                    /* Seamless Reading Paragraph */
                    <div className="py-1.5">
                      {showJp && blk.source_jp && (
                        <div className="text-xs mb-1 leading-relaxed" style={{ color: 'var(--text-muted)' }}>
                          {blk.source_jp}
                        </div>
                      )}

                      {editingBlockId === blk.id ? (
                        <div className="space-y-2 py-1">
                          <div className="flex gap-1 text-xs">
                            <button
                              type="button"
                              onClick={() => setDraftText((t) => `${t} **kalın**`)}
                              className="studio-btn studio-btn-ghost text-xs py-0.5 px-2 font-bold"
                            >
                              B
                            </button>
                            <button
                              type="button"
                              onClick={() => setDraftText((t) => `${t} *italik*`)}
                              className="studio-btn studio-btn-ghost text-xs py-0.5 px-2 italic"
                            >
                              I
                            </button>
                            <button
                              type="button"
                              onClick={() => setDraftText((t) => `${t} __altı çizili__`)}
                              className="studio-btn studio-btn-ghost text-xs py-0.5 px-2 underline"
                            >
                              U
                            </button>
                          </div>
                          <textarea
                            rows={3}
                            className="studio-input reader-prose"
                            value={draftText}
                            onChange={(e) => setDraftText(e.target.value)}
                            autoFocus
                          />
                          <div className="flex gap-2">
                            <button onClick={() => saveBlockText(blk)} className="studio-btn studio-btn-primary text-xs py-1">
                              Kaydet
                            </button>
                            <button onClick={() => setEditingBlockId(null)} className="studio-btn studio-btn-ghost text-xs py-1">
                              İptal
                            </button>
                          </div>
                        </div>
                      ) : (
                        <p
                          onClick={() => {
                            setEditingBlockId(blk.id)
                            setDraftText(blk.translated_tr)
                          }}
                          className="reader-prose cursor-text m-0"
                        >
                          {hasApprovedSpeaker && (
                            <strong
                              onClick={(e) => {
                                e.stopPropagation()
                                setSpeakerPopoverBlock(blk)
                                setSpeakerInput(blk.speaker_name)
                              }}
                              className="cursor-pointer hover:underline mr-1.5"
                              title="Konuşmacıyı düzenle"
                            >
                              {blk.speaker_name}:
                            </strong>
                          )}
                          {renderFormattedText(blk.translated_tr, blk.glossary_matches || [], (m) =>
                            setActiveTerm({ match: m, newTr: m.tr })
                          )}
                        </p>
                      )}
                    </div>
                  )}

                  {/* Ultra-minimal hover-only "+" insertion hairline between paragraphs */}
                  <div className="relative h-4 flex items-center justify-center">
                    <div
                      className={`w-full h-px transition-opacity ${
                        openInsertMenuAfter === blk.id ? 'opacity-60' : 'opacity-0 group-hover:opacity-35'
                      }`}
                      style={{ backgroundColor: 'var(--outline)' }}
                    />
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        setOpenInsertMenuAfter(openInsertMenuAfter === blk.id ? null : blk.id)
                      }}
                      title="Blok Ekle (Görsel / Sahne Ayırıcı / Ç.N.)"
                      className={`absolute w-5 h-5 rounded-full flex items-center justify-center border cursor-pointer transition-opacity ${
                        openInsertMenuAfter === blk.id ? 'opacity-100' : 'opacity-0 group-hover:opacity-90'
                      }`}
                      style={{
                        backgroundColor: 'var(--surface-alt)',
                        borderColor: 'var(--outline)',
                        color: 'var(--text-sub)',
                      }}
                    >
                      <Plus size={12} />
                    </button>

                    {openInsertMenuAfter === blk.id && (
                      <div
                        onClick={(e) => e.stopPropagation()}
                        className="absolute top-5 z-30 flex items-center gap-1 px-2 py-1 rounded-lg border shadow-lg text-xs"
                        style={{ backgroundColor: 'var(--surface-alt)', borderColor: 'var(--outline)' }}
                      >
                        <button
                          onClick={() => {
                            setOpenInsertMenuAfter(null)
                            setInsertImageAfter(blk.id)
                          }}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded hover:bg-white/10 cursor-pointer"
                        >
                          <ImageIcon size={12} /> Görsel
                        </button>
                        <button
                          onClick={() => handleInsertSceneBreak(blk.id)}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded hover:bg-white/10 cursor-pointer"
                        >
                          <Minus size={12} /> Sahne Ayırıcı
                        </button>
                        <button
                          onClick={() => {
                            setOpenInsertMenuAfter(null)
                            setInsertNoteAfter(blk.id)
                          }}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded hover:bg-white/10 cursor-pointer"
                        >
                          <MessageSquarePlus size={12} /> Ç.N.
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </React.Fragment>
            )
          })}
        </div>
      </div>

      {/* Speaker Detail & Edit Popover */}
      {speakerPopoverBlock && (
        <div
          className="fixed inset-0 z-40 flex items-center justify-center p-4 bg-black/50"
          onClick={() => setSpeakerPopoverBlock(null)}
        >
          <div className="studio-card w-full max-w-md p-5 space-y-3" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold">Konuşmacı Detayı & Düzenleme</span>
              <button onClick={() => setSpeakerPopoverBlock(null)} className="cursor-pointer"><X size={16} /></button>
            </div>

            {speakerPopoverBlock.speaker_suggestion && (
              <div className="p-3 rounded-lg text-xs space-y-1" style={{ backgroundColor: 'var(--bg)' }}>
                <div>
                  <span style={{ color: 'var(--text-muted)' }}>AI Önerisi:</span>{' '}
                  <strong style={{ color: 'var(--accent)' }}>{speakerPopoverBlock.speaker_suggestion.speaker}</strong>{' '}
                  <span style={{ color: 'var(--text-muted)' }}>
                    (%{Math.round(speakerPopoverBlock.speaker_suggestion.confidence * 100)})
                  </span>
                </div>
                {speakerPopoverBlock.speaker_suggestion.reason && (
                  <div style={{ color: 'var(--text-sub)' }}>
                    {speakerPopoverBlock.speaker_suggestion.reason}
                  </div>
                )}
              </div>
            )}

            <div>
              <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>
                Konuşmacı Adı (veya ???)
              </label>
              <input
                list="known-speakers-list"
                className="studio-input"
                value={speakerInput}
                onChange={(e) => setSpeakerInput(e.target.value)}
                placeholder="Subaru, Emilia, Natsumi, ???..."
                autoFocus
              />
              <datalist id="known-speakers-list">
                <option value="???" />
                {knownSpeakers.map((s) => (
                  <option key={s} value={s} />
                ))}
              </datalist>
            </div>

            <div className="flex flex-wrap gap-2 justify-end">
              <button
                onClick={() => handleSpeakerAction(speakerPopoverBlock, 'reject')}
                className="studio-btn studio-btn-danger text-xs"
              >
                <X size={13} /> Kaldır / Reddet
              </button>
              <button
                onClick={() => handleSpeakerAction(speakerPopoverBlock, 'change', speakerInput)}
                disabled={!speakerInput.trim()}
                className="studio-btn studio-btn-primary text-xs"
              >
                <Check size={13} /> Yalnız Bu Satıra Uygula
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 409 Edit Conflict Resolution Modal */}
      {conflictState && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60">
          <div className="studio-card w-full max-w-xl p-5 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold" style={{ color: 'var(--warning)' }}>
                Düzenleme Çakışması (Başka biri bu paragrafı güncelledi)
              </span>
              <button onClick={() => setConflictState(null)}><X size={16} /></button>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              <div className="p-3 rounded-lg space-y-1" style={{ backgroundColor: 'var(--bg)' }}>
                <div className="font-semibold" style={{ color: 'var(--accent)' }}>Sunucudaki Güncel Metin</div>
                <div className="whitespace-pre-wrap">{conflictState.serverBlock.translated_tr}</div>
              </div>
              <div className="p-3 rounded-lg space-y-1" style={{ backgroundColor: 'var(--bg)' }}>
                <div className="font-semibold" style={{ color: 'var(--warning)' }}>Sizin Taslağınız</div>
                <div className="whitespace-pre-wrap">{conflictState.localText}</div>
              </div>
            </div>
            <div className="flex flex-wrap gap-2 justify-end">
              <button
                onClick={() => {
                  setBlocks((prev) => prev.map((b) => (b.id === conflictState.blockId ? conflictState.serverBlock : b)))
                  setDraftText(conflictState.serverBlock.translated_tr)
                  setConflictState(null)
                }}
                className="studio-btn studio-btn-soft text-xs"
              >
                Sunucudakini Al
              </button>
              <button
                onClick={async () => {
                  const updated = await api.updateBlock(conflictState.blockId, {
                    translated_tr: conflictState.localText,
                    version: conflictState.serverBlock.version,
                  })
                  setBlocks((prev) => prev.map((b) => (b.id === updated.id ? updated : b)))
                  setEditingBlockId(null)
                  setConflictState(null)
                }}
                className="studio-btn studio-btn-primary text-xs"
              >
                Benim Metnimle Kaydet
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Glossary Popover Modal */}
      {activeTerm && (
        <div
          className="fixed inset-0 z-40 flex items-center justify-center p-4 bg-black/50"
          onClick={() => setActiveTerm(null)}
        >
          <div className="studio-card w-full max-w-md p-5 space-y-3" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold">Sözlük Terimi</span>
              <button onClick={() => setActiveTerm(null)} className="cursor-pointer"><X size={16} /></button>
            </div>
            <div className="text-xs space-y-1">
              <div><span style={{ color: 'var(--text-muted)' }}>Japonca:</span> <strong>{activeTerm.match.jp}</strong></div>
              <div><span style={{ color: 'var(--text-muted)' }}>Kategori:</span> {activeTerm.match.category}</div>
            </div>
            <div>
              <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>Türkçe Karşılık</label>
              <input
                className="studio-input"
                value={activeTerm.newTr}
                onChange={(e) => setActiveTerm({ ...activeTerm, newTr: e.target.value })}
              />
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                onClick={async () => {
                  await api.verifyGlossaryTerm(activeTerm.match.term_id)
                  setActiveTerm(null)
                  setNotice('Terim sözlükte onaylandı.')
                  loadAll(true)
                }}
                className="studio-btn studio-btn-soft text-xs"
              >
                <Check size={14} /> Onayla
              </button>
              <button
                onClick={async () => {
                  const res = await api.updateGlossaryTerm(activeTerm.match.term_id, {
                    tr_term: activeTerm.newTr,
                    apply_to_chapter_id: chapterId,
                  })
                  setActiveTerm(null)
                  setNotice(`Sözlük güncellendi (${res.updated_blocks} paragrafta uygulandı).`)
                  loadAll(true)
                }}
                className="studio-btn studio-btn-primary text-xs"
              >
                Kaydet ve Bu Bölümde Uygula
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Insert Image Modal */}
      {insertImageAfter !== null && (
        <div
          className="fixed inset-0 z-40 flex items-center justify-center p-4 bg-black/50"
          onClick={closeImageModal}
        >
          <form onSubmit={handleInsertImageSubmit} className="studio-card w-full max-w-md p-5 space-y-3" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold">Bölüm Arasına Görsel Ekle</span>
              <button type="button" onClick={closeImageModal}><X size={16} /></button>
            </div>
            <div>
              <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>Dosya Yükle (PNG/JPG/WEBP)</label>
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp"
                className="studio-input text-xs"
                onChange={async (e) => {
                  const f = e.target.files?.[0]
                  if (!f) return
                  const up = await api.uploadImage(chapterId, f)
                  setImgLocalPath(up.filename)
                  setImgUrl('')
                }}
              />
              {imgLocalPath && <div className="text-xs mt-1" style={{ color: 'var(--success)' }}>Yüklendi: {imgLocalPath}</div>}
            </div>
            <div>
              <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>veya Görsel URL'si</label>
              <input className="studio-input" value={imgUrl} onChange={(e) => setImgUrl(e.target.value)} placeholder="https://www.rezeroturkce.com/wp-content/uploads/..." />
            </div>
            <div>
              <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>Görsel Sahibi / Çizer Linki</label>
              <input className="studio-input" value={imgCreditUrl} onChange={(e) => setImgCreditUrl(e.target.value)} placeholder="https://x.com/..." />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <input className="studio-input" value={imgCreditLabel} onChange={(e) => setImgCreditLabel(e.target.value)} placeholder="Görsel Sahibi" />
              <input className="studio-input" value={imgAlt} onChange={(e) => setImgAlt(e.target.value)} placeholder="Alt metin (opsiyonel)" />
            </div>
            <button type="submit" className="studio-btn studio-btn-primary w-full">Görseli Ekle</button>
          </form>
        </div>
      )}

      {/* Insert Translator Note Modal */}
      {insertNoteAfter !== null && (
        <div
          className="fixed inset-0 z-40 flex items-center justify-center p-4 bg-black/50"
          onClick={closeNoteModal}
        >
          <form onSubmit={handleInsertNoteSubmit} className="studio-card w-full max-w-md p-5 space-y-3" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold">Çevirmen Notu Ekle</span>
              <button type="button" onClick={closeNoteModal}><X size={16} /></button>
            </div>
            <select className="studio-input" value={noteStyle} onChange={(e) => setNoteStyle(e.target.value as 'inline' | 'footer')}>
              <option value="inline">Satır içi: (Ç.N: ...)</option>
              <option value="footer">Bölüm sonu: # ...</option>
            </select>
            <textarea rows={3} className="studio-input" value={noteText} onChange={(e) => setNoteText(e.target.value)} placeholder="Notunuz..." required />
            <button type="submit" className="studio-btn studio-btn-primary w-full">Notu Ekle</button>
          </form>
        </div>
      )}

      {/* Revision History Drawer */}
      {showHistory && (
        <div className="fixed inset-0 z-40 flex justify-end bg-black/50" onClick={() => setShowHistory(false)}>
          <div
            className="w-full max-w-md h-full overflow-y-auto p-5 space-y-3 border-l"
            style={{ backgroundColor: 'var(--surface)', borderColor: 'var(--divider)' }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold">Düzenleme Geçmişi</span>
              <button onClick={() => setShowHistory(false)}><X size={16} /></button>
            </div>
            {revisions.length === 0 ? (
              <div className="text-xs" style={{ color: 'var(--text-muted)' }}>Henüz düzenleme kaydı yok.</div>
            ) : (
              revisions.map((r) => (
                <div key={r.id} className="p-3 rounded-lg space-y-1.5 text-xs" style={{ backgroundColor: 'var(--surface-alt)' }}>
                  <div className="flex justify-between">
                    <strong>{r.user_name}</strong>
                    <span style={{ color: 'var(--text-muted)' }}>{ACTION_LABELS_TR[r.action] || r.action}</span>
                  </div>
                  {r.old_speaker !== r.new_speaker && (
                    <div>Konuşmacı: <span style={{ color: 'var(--danger)' }}>{r.old_speaker || '—'}</span> → <span style={{ color: 'var(--success)' }}>{r.new_speaker || '—'}</span></div>
                  )}
                  {r.old_text !== r.new_text && (
                    <div className="space-y-1">
                      {r.old_text && <div className="line-through opacity-70" style={{ color: 'var(--danger)' }}>{r.old_text}</div>}
                      {r.new_text && <div style={{ color: 'var(--success)' }}>{r.new_text}</div>}
                    </div>
                  )}
                  {r.block_id && r.action !== 'insert_block' && r.action !== 'delete_block' && (
                    <button
                      onClick={async () => {
                        await api.restoreRevision(r.id)
                        setShowHistory(false)
                        loadAll(true)
                      }}
                      className="studio-btn studio-btn-ghost text-[11px] py-0.5 px-2"
                    >
                      <RotateCcw size={11} /> Geri Al
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* Gutenberg Export & WP Push Modal */}
      {exportData && (
        <div className="fixed inset-0 z-40 flex items-center justify-center p-4 bg-black/50" onClick={() => setExportData(null)}>
          <div className="studio-card w-full max-w-3xl max-h-[85vh] flex flex-col p-5 space-y-3" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold">rezeroturkce.com Çıktısı (WordPress Gutenberg)</span>
              <button onClick={() => setExportData(null)}><X size={16} /></button>
            </div>

            {exportData.local_images_warning.length > 0 && (
              <div className="p-3 rounded-lg text-xs flex flex-wrap items-center justify-between gap-2" style={{ backgroundColor: 'var(--surface-alt)', color: 'var(--warning)' }}>
                <span>
                  Bu bölümde {exportData.local_images_warning.length} yerel görsel var. Manuel kopyalıyorsanız görselleri indirip WP Medya'ya yükleyin; WP Taslak Gönder otomatik yükler.
                </span>
                <a href={`/api/chapters/${chapterId}/export/images.zip`} className="studio-btn studio-btn-soft text-xs py-1">
                  <Download size={13} /> Görselleri İndir (.zip)
                </a>
              </div>
            )}

            {exportNotice && (
              <div className="p-2.5 rounded-lg text-xs" style={{ backgroundColor: 'var(--accent-soft)', color: 'var(--accent-soft-on)' }}>
                {exportNotice}
              </div>
            )}

            <textarea
              readOnly
              rows={14}
              className="studio-input font-mono text-xs flex-1"
              value={exportData.html}
            />

            <div className="flex flex-wrap gap-2 justify-end">
              <button
                onClick={async () => {
                  const ok = await copyToClipboard(exportData.html)
                  setExportNotice(ok ? 'Gutenberg HTML panoya kopyalandı.' : 'Kopyalanamadı, metni elle seçip kopyalayın.')
                }}
                className="studio-btn studio-btn-soft"
              >
                <Copy size={14} /> Gutenberg HTML Kopyala
              </button>
              <button
                onClick={() => {
                  const safeTitle = exportData.title.replace(/</g, '&lt;').replace(/>/g, '&gt;')
                  const fullDoc = `<!doctype html>\n<html lang="tr">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1.0">\n<title>${safeTitle}</title>\n<style>body{max-width:760px;margin:2rem auto;padding:0 1.25rem;background:#1a1a1a;color:#d1d5db;font-family:system-ui,-apple-system,sans-serif;line-height:1.9;font-size:1.08rem}h1{text-align:center;color:#f3f4f6}figure{text-align:center;margin:2rem 0}img{max-width:100%;height:auto;border-radius:8px}figcaption{font-size:.85rem;color:#9ca3af;margin-top:.5rem}a{color:#a698d9}.has-text-align-center{text-align:center}</style>\n</head>\n<body>\n<h1>${safeTitle}</h1>\n${exportData.html}\n</body>\n</html>`
                  const blob = new Blob(['\uFEFF' + fullDoc], { type: 'text/html;charset=utf-8' })
                  const url = URL.createObjectURL(blob)
                  const a = document.createElement('a')
                  a.href = url
                  a.download = `bolum_${chapter.chapter_key}_gutenberg.html`
                  a.click()
                  setTimeout(() => URL.revokeObjectURL(url), 1000)
                }}
                className="studio-btn studio-btn-ghost"
              >
                <Download size={14} /> .html İndir
              </button>
              {wpConfigured && (user?.role === 'admin' || user?.role === 'editor') && (
                <button onClick={handlePushWp} disabled={wpBusy} className="studio-btn studio-btn-primary">
                  <Send size={14} /> {wpBusy ? 'Gönderiliyor...' : "WordPress'e Taslak Gönder"}
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
