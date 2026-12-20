import { useEffect, useRef, useState } from 'react'
import { CopyPlus, Download, ExternalLink, Play, RefreshCw, Search, Square } from 'lucide-react'
import { api, ChapterSummary } from '../api/client'

const STATUS_LABELS: Record<string, string> = {
  draft: 'Taslak',
  translating: 'Çevriliyor',
  translated: 'Çevrildi',
  in_review: 'İncelemede',
  ready: 'Yayına Hazır',
  published: 'Yayınlandı',
}

interface TranslatePageProps {
  onOpenEditor: (chapterId: number) => void
}

interface ArcItem {
  arc_number: number
  title: string
}

interface ArcChapterItem {
  index: number
  arc_number: number
  chapter_key: string
  title_jp: string
  url: string
  is_interlude: boolean
  update_date: string
}

export function TranslatePage({ onOpenEditor }: TranslatePageProps) {
  const [sourceMode, setSourceMode] = useState<'arc' | 'manual' | 'url'>('arc')
  const [arcs, setArcs] = useState<ArcItem[]>([])
  const [selectedArc, setSelectedArc] = useState<number>(10)
  const [chapterKey, setChapterKey] = useState('')
  const [arcChapters, setArcChapters] = useState<ArcChapterItem[]>([])
  const [arcLoading, setArcLoading] = useState(false)
  const [chapterSearch, setChapterSearch] = useState('')

  const [syosetuUrl, setSyosetuUrl] = useState('')
  const [titleJp, setTitleJp] = useState('')
  const [rawJp, setRawJp] = useState('')
  const [keyMode, setKeyMode] = useState('auto')

  const [activeChapter, setActiveChapter] = useState<ChapterSummary | null>(null)
  const [progress, setProgress] = useState({ done: 0, total: 0 })
  const [logs, setLogs] = useState<string[]>([])
  const [running, setRunning] = useState(false)
  const [busyFetch, setBusyFetch] = useState(false)
  const [error, setError] = useState('')
  const [duplicateMatches, setDuplicateMatches] = useState<ChapterSummary[]>([])
  const sseRef = useRef<EventSource | null>(null)
  const pollRef = useRef<number | null>(null)

  const stopMonitors = () => {
    sseRef.current?.close()
    sseRef.current = null
    if (pollRef.current !== null) {
      window.clearInterval(pollRef.current)
      pollRef.current = null
    }
  }

  useEffect(() => {
    api.getSyosetuArcs().then(setArcs).catch(() => {})
    return () => stopMonitors()
  }, [])

  const loadArcChapters = async (arcNum: number, refresh = false) => {
    setArcLoading(true)
    setError('')
    try {
      const list = await api.getSyosetuArcChapters(arcNum, refresh)
      setArcChapters(list)
    } catch (e: any) {
      setError(e?.message || `Kısım ${arcNum} fihristi yüklenemedi.`)
      setArcChapters([])
    } finally {
      setArcLoading(false)
    }
  }

  useEffect(() => {
    if (sourceMode === 'arc') {
      loadArcChapters(selectedArc, false)
    }
  }, [selectedArc, sourceMode])

  const startTranslationFlow = async (ch: ChapterSummary) => {
    stopMonitors()
    setActiveChapter(ch)
    setProgress({ done: ch.translation_progress, total: ch.total_paragraphs })
    setLogs([`Bölüm hazırlandı (${ch.total_paragraphs} paragraf). Çeviri başlatılıyor...`])
    setRunning(true)
    setError('')

    const es = new EventSource(`/api/chapters/${ch.id}/events`, { withCredentials: true })
    sseRef.current = es

    es.addEventListener('log', (ev) => {
      const d = JSON.parse((ev as MessageEvent).data)
      if (d?.message) setLogs((prev) => [...prev.slice(-80), d.message])
    })
    es.addEventListener('progress', (ev) => {
      const d = JSON.parse((ev as MessageEvent).data)
      setProgress({ done: d.done, total: d.total })
    })
    es.addEventListener('completed', (ev) => {
      const d = JSON.parse((ev as MessageEvent).data)
      setProgress({ done: d.done, total: d.total })
      setLogs((prev) => [
        ...prev,
        d.incomplete > 0
          ? `Çeviri bitti (${d.incomplete} paragraf eksik kaldı — Editörden devam edebilirsiniz).`
          : 'Çeviri tamamlandı! Editörde açabilirsiniz.',
      ])
      setRunning(false)
      stopMonitors()
    })
    es.addEventListener('cancelled', () => {
      setLogs((prev) => [...prev, 'Çeviri durduruldu. Kaldığınız yerden devam edebilirsiniz.'])
      setRunning(false)
      stopMonitors()
    })
    es.addEventListener('job_error', (ev) => {
      const d = JSON.parse((ev as MessageEvent).data)
      setError(d.message || 'Çeviri sırasında hata oluştu.')
      setRunning(false)
      stopMonitors()
    })

    // Polling fallback so progress/errors are never missed even if SSE drops
    pollRef.current = window.setInterval(async () => {
      try {
        const latest = await api.getChapter(ch.id)
        setActiveChapter(latest)
        setProgress({ done: latest.translation_progress, total: latest.total_paragraphs })
        if (latest.recent_logs && latest.recent_logs.length > 0) {
          setLogs(latest.recent_logs)
        }
        if (latest.last_error) {
          setError(latest.last_error)
        }
        if (!latest.is_running && latest.status !== 'translating') {
          setRunning(false)
          stopMonitors()
        }
      } catch {
        // ignore transient poll error
      }
    }, 2000)

    try {
      await api.startTranslate(ch.id, keyMode)
    } catch (e: any) {
      setError(e?.message || 'Çeviri başlatılamadı.')
      setRunning(false)
      stopMonitors()
    }
  }

  useEffect(() => {
    setDuplicateMatches([])
  }, [selectedArc, chapterKey, syosetuUrl, sourceMode])

  const handleFetchAndTranslate = async (overrideKey?: string, forceCopy = false) => {
    setError('')
    const targetKey = (overrideKey ?? chapterKey).trim()
    if (sourceMode === 'arc' && !targetKey) {
      setError('Lütfen bir bölüm numarası seçin veya yazın (örn: 20).')
      return
    }
    if (sourceMode === 'manual' && !rawJp.trim()) {
      setError('Lütfen Japonca metin girin.')
      return
    }
    if (sourceMode === 'url' && !syosetuUrl.trim()) {
      setError('Lütfen Syosetu bölüm bağlantısı girin.')
      return
    }

    setBusyFetch(true)
    try {
      if (!forceCopy) {
        const matches = await api.checkDuplicateChapter({
          arc_number: selectedArc,
          chapter_key: sourceMode === 'manual' ? targetKey || '1' : targetKey || undefined,
          source_url: sourceMode === 'url' ? syosetuUrl.trim() : undefined,
        })
        if (matches.length > 0) {
          setDuplicateMatches(matches)
          return
        }
      }
      setDuplicateMatches([])

      let ch: ChapterSummary
      if (sourceMode === 'arc') {
        ch = await api.fetchByArc({ arc_number: selectedArc, chapter_key: targetKey })
      } else if (sourceMode === 'manual') {
        ch = await api.createChapter({
          arc_number: selectedArc,
          chapter_key: targetKey || '1',
          source_title_jp: titleJp.trim(),
          raw_jp_text: rawJp,
        })
      } else {
        ch = await api.fetchSyosetu({
          url: syosetuUrl.trim(),
          arc_number: selectedArc,
          chapter_key: targetKey || undefined,
        })
      }
      await startTranslationFlow(ch)
    } catch (e: any) {
      setError(e?.message || 'Bölüm çekilemedi veya oluşturulamadı.')
    } finally {
      setBusyFetch(false)
    }
  }

  const handleCancel = async () => {
    if (activeChapter) {
      await api.cancelTranslate(activeChapter.id)
    }
  }

  const filteredArcChapters = arcChapters.filter((it) => {
    const q = chapterSearch.trim().toLowerCase()
    if (!q) return true
    return it.chapter_key.toLowerCase().includes(q) || it.title_jp.toLowerCase().includes(q)
  })

  const pct = progress.total > 0 ? Math.round((progress.done / progress.total) * 100) : 0

  return (
    <div className="max-w-4xl mx-auto p-4 md:p-6 space-y-5">
      <div>
        <h1 className="text-xl font-semibold">Yeni Bölüm Çevir</h1>
        <p className="text-xs mt-0.5" style={{ color: 'var(--text-muted)' }}>
          Kısım ve bölüm numarası seçerek Syosetu'dan otomatik çekin ve Gemini + Sözlük ile çevirin.
        </p>
      </div>

      <div className="flex flex-wrap gap-2">
        <button
          onClick={() => setSourceMode('arc')}
          className={`studio-btn ${sourceMode === 'arc' ? 'studio-btn-soft' : 'studio-btn-ghost'}`}
        >
          Kısım & Bölüm Seç
        </button>
        <button
          onClick={() => setSourceMode('manual')}
          className={`studio-btn ${sourceMode === 'manual' ? 'studio-btn-soft' : 'studio-btn-ghost'}`}
        >
          Manuel JP Metin
        </button>
        <button
          onClick={() => setSourceMode('url')}
          className={`studio-btn ${sourceMode === 'url' ? 'studio-btn-soft' : 'studio-btn-ghost'}`}
        >
          Syosetu URL
        </button>
      </div>

      <div className="studio-card p-5 space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div>
            <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>
              Kısım (Arc)
            </label>
            <select
              className="studio-input"
              value={selectedArc}
              onChange={(e) => setSelectedArc(Number(e.target.value))}
            >
              {(arcs.length > 0
                ? arcs
                : Array.from({ length: 10 }, (_, i) => ({ arc_number: i + 1, title: `Kısım ${i + 1}` }))
              ).map((a) => (
                <option key={a.arc_number} value={a.arc_number}>
                  {a.title}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>
              Bölüm No
            </label>
            <input
              className="studio-input"
              value={chapterKey}
              onChange={(e) => setChapterKey(e.target.value)}
              placeholder="Bölüm numarası (örn: 1, 11.5)"
            />
          </div>
          <div>
            <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>
              API Anahtarı Kaynağı
            </label>
            <select className="studio-input" value={keyMode} onChange={(e) => setKeyMode(e.target.value)}>
              <option value="auto">Hibrit (Önce Kişisel, Sonra Ortak)</option>
              <option value="shared">Yalnız Ortak Ekip Havuzu</option>
              <option value="personal">Yalnız Kişisel Anahtarım</option>
            </select>
          </div>
        </div>

        {sourceMode === 'arc' && (
          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="relative flex-1 min-w-[180px]">
                <Search size={14} className="absolute left-3 top-2.5" style={{ color: 'var(--text-muted)' }} />
                <input
                  className="studio-input pl-8 py-1.5 text-xs"
                  value={chapterSearch}
                  onChange={(e) => setChapterSearch(e.target.value)}
                  placeholder={`Kısım ${selectedArc} içinde ara (bölüm no veya başlık)...`}
                />
              </div>
              <button
                type="button"
                disabled={arcLoading}
                onClick={() => loadArcChapters(selectedArc, true)}
                className="studio-btn studio-btn-ghost text-xs py-1.5"
              >
                <RefreshCw size={13} className={arcLoading ? 'animate-spin' : ''} /> Fihristi Yenile
              </button>
            </div>

            <div
              className="max-h-56 overflow-y-auto rounded-lg border divide-y"
              style={{ borderColor: 'var(--divider)', backgroundColor: 'var(--bg)' }}
            >
              {arcLoading ? (
                <div className="p-4 text-xs text-center" style={{ color: 'var(--text-muted)' }}>
                  Kısım {selectedArc} bölümleri Syosetu'dan yükleniyor...
                </div>
              ) : filteredArcChapters.length === 0 ? (
                <div className="p-4 text-xs text-center" style={{ color: 'var(--text-muted)' }}>
                  Bölüm bulunamadı.
                </div>
              ) : (
                filteredArcChapters.map((it) => {
                  const selected = it.chapter_key.toLowerCase() === chapterKey.trim().toLowerCase()
                  return (
                    <button
                      type="button"
                      key={it.url}
                      onClick={() => setChapterKey(it.chapter_key)}
                      className="w-full text-left px-3 py-2 text-xs flex items-center justify-between gap-2 cursor-pointer transition-colors"
                      style={{
                        backgroundColor: selected ? 'var(--accent-soft)' : 'transparent',
                        color: selected ? 'var(--accent-soft-on)' : 'var(--text)',
                      }}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <span
                          className="font-mono font-semibold px-1.5 py-0.5 rounded shrink-0"
                          style={{ backgroundColor: 'var(--surface-alt)', color: 'var(--accent)' }}
                        >
                          Bölüm {it.chapter_key}
                        </span>
                        <span className="truncate">{it.title_jp}</span>
                      </div>
                      {it.update_date && (
                        <span className="text-[11px] shrink-0" style={{ color: 'var(--text-muted)' }}>
                          {it.update_date.slice(0, 10)}
                        </span>
                      )}
                    </button>
                  )
                })
              )}
            </div>
          </div>
        )}

        {sourceMode === 'url' && (
          <div>
            <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>
              Syosetu Bölüm Linki
            </label>
            <input
              className="studio-input"
              value={syosetuUrl}
              onChange={(e) => setSyosetuUrl(e.target.value)}
              placeholder="https://ncode.syosetu.com/n2267be/810/"
            />
          </div>
        )}

        {sourceMode === 'manual' && (
          <div className="space-y-3">
            <div>
              <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>
                Japonca Başlık (Opsiyonel)
              </label>
              <input className="studio-input" value={titleJp} onChange={(e) => setTitleJp(e.target.value)} placeholder="Japonca başlık (opsiyonel)" />
            </div>
            <div>
              <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>
                Japonca Bölüm Metni
              </label>
              <textarea
                rows={8}
                className="studio-input font-mono text-xs"
                value={rawJp}
                onChange={(e) => setRawJp(e.target.value)}
                placeholder="Japonca paragrafları buraya yapıştırın..."
              />
            </div>
          </div>
        )}

        {error && (
          <div className="p-3 rounded-lg text-xs" style={{ backgroundColor: 'var(--danger-bg)', color: 'var(--danger-on)' }}>
            {error}
          </div>
        )}

        {duplicateMatches.length > 0 && (
          <div
            className="p-4 rounded-lg border space-y-3 text-xs"
            style={{ backgroundColor: 'var(--surface-alt)', borderColor: 'var(--accent)' }}
          >
            <div>
              <div className="font-semibold" style={{ color: 'var(--text)' }}>
                Bu bölüm zaten mevcut ({duplicateMatches.length} kayıt)
              </div>
              <p className="mt-0.5" style={{ color: 'var(--text-muted)' }}>
                Mevcut bölümü açıp kaldığınız yerden devam edebilir veya farklı bir modelle karşılaştırmak için yeni kopya oluşturabilirsiniz.
              </p>
            </div>
            <div className="space-y-1.5">
              {duplicateMatches.map((m) => (
                <div
                  key={m.id}
                  className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg"
                  style={{ backgroundColor: 'var(--bg)' }}
                >
                  <div className="min-w-0">
                    <div className="font-medium truncate">
                      #{m.id} — {m.title_tr || m.source_title_jp || `Kısım ${m.arc_number ?? '?'}, Bölüm ${m.chapter_key}`}
                    </div>
                    <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                      İlerleme: {m.translation_progress}/{m.total_paragraphs} paragraf • Durum: {STATUS_LABELS[m.status] || m.status}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => onOpenEditor(m.id)}
                    className="studio-btn studio-btn-soft text-xs py-1"
                  >
                    <ExternalLink size={13} /> Mevcut Bölümü Aç
                  </button>
                </div>
              ))}
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={running || busyFetch}
                onClick={() => handleFetchAndTranslate(undefined, true)}
                className="studio-btn studio-btn-primary text-xs"
              >
                <CopyPlus size={14} /> Yeni Kopya Oluştur ve Çevir
              </button>
              <button
                type="button"
                onClick={() => setDuplicateMatches([])}
                className="studio-btn studio-btn-ghost text-xs"
              >
                Vazgeç
              </button>
            </div>
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => handleFetchAndTranslate()}
            disabled={running || busyFetch}
            className="studio-btn studio-btn-primary"
          >
            {sourceMode === 'manual' ? <Play size={15} /> : <Download size={15} />}
            {busyFetch
              ? 'Bölüm Çekiliyor...'
              : running
                ? 'Çevriliyor...'
                : sourceMode === 'manual'
                  ? 'Çeviriyi Başlat'
                  : 'Çek ve Çeviriyi Başlat'}
          </button>
          {running && (
            <button onClick={handleCancel} className="studio-btn studio-btn-danger">
              <Square size={14} /> Durdur
            </button>
          )}
          {!running && activeChapter && progress.done < progress.total && (
            <button
              onClick={() => startTranslationFlow(activeChapter)}
              className="studio-btn studio-btn-soft"
            >
              <Play size={14} /> Kaldığı Yerden Devam Et ({progress.done}/{progress.total})
            </button>
          )}
          {activeChapter && (
            <button onClick={() => onOpenEditor(activeChapter.id)} className="studio-btn studio-btn-soft">
              Bölümü Editörde Aç →
            </button>
          )}
        </div>
      </div>

      {(running || logs.length > 0) && (
        <div className="studio-card p-4 space-y-3">
          <div className="flex items-center justify-between text-xs">
            <span>İlerleme: {progress.done} / {progress.total} paragraf</span>
            <span style={{ color: 'var(--accent)' }}>%{pct}</span>
          </div>
          <div className="h-2 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--surface-alt)' }}>
            <div
              className="h-full transition-all duration-300"
              style={{ width: `${pct}%`, backgroundColor: 'var(--accent)' }}
            />
          </div>
          <div
            className="p-3 rounded-lg font-mono text-xs max-h-48 overflow-y-auto space-y-1"
            style={{ backgroundColor: 'var(--bg)', color: 'var(--text-sub)' }}
          >
            {logs.map((line, i) => (
              <div key={i}>{line}</div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
