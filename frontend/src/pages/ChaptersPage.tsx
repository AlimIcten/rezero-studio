import { useEffect, useState } from 'react'
import { Edit3, Plus, Trash2 } from 'lucide-react'
import { api, ChapterSummary } from '../api/client'
import { useAuth } from '../context/AuthContext'

const STATUS_LABELS: Record<string, string> = {
  all: 'Tümü',
  draft: 'Taslak',
  translating: 'Çevriliyor',
  translated: 'Çevrildi',
  in_review: 'İncelemede',
  ready: 'Yayına Hazır',
  published: 'Yayınlandı',
}

interface ChaptersPageProps {
  onOpenEditor: (chapterId: number) => void
  onNewTranslation: () => void
}

export function ChaptersPage({ onOpenEditor, onNewTranslation }: ChaptersPageProps) {
  const { user } = useAuth()
  const [chapters, setChapters] = useState<ChapterSummary[]>([])
  const [statusFilter, setStatusFilter] = useState('all')
  const [loading, setLoading] = useState(true)

  const load = async (st = statusFilter) => {
    setLoading(true)
    try {
      setChapters(await api.listChapters(st))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load(statusFilter)
  }, [statusFilter])

  const handleDelete = async (id: number) => {
    if (!confirm('Bu bölümü ve tüm düzenleme geçmişini silmek istiyor musunuz?')) return
    await api.deleteChapter(id)
    load(statusFilter)
  }

  return (
    <div className="max-w-5xl mx-auto p-4 md:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
        <div>
          <h1 className="text-xl font-semibold">Bölümler</h1>
          <p className="text-xs mt-0.5" style={{ color: 'var(--text-muted)' }}>
            Çevrilen ve editör incelemesindeki bölümler
          </p>
        </div>
        <button onClick={onNewTranslation} className="studio-btn studio-btn-primary">
          <Plus size={16} /> Yeni Bölüm Çevir
        </button>
      </div>

      <div className="flex flex-wrap gap-1.5 mb-5">
        {Object.entries(STATUS_LABELS).map(([key, label]) => (
          <button
            key={key}
            onClick={() => setStatusFilter(key)}
            className={`studio-btn text-xs py-1.5 px-3 ${statusFilter === key ? 'studio-btn-soft' : 'studio-btn-ghost'}`}
          >
            {label}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="text-sm py-12 text-center" style={{ color: 'var(--text-muted)' }}>
          Yükleniyor...
        </div>
      ) : chapters.length === 0 ? (
        <div className="studio-card p-8 text-center">
          <p className="text-sm mb-3" style={{ color: 'var(--text-sub)' }}>
            Henüz bu durumda bölüm yok.
          </p>
          <button onClick={onNewTranslation} className="studio-btn studio-btn-soft">
            Syosetu'dan Bölüm Çek veya Metin Yapıştır
          </button>
        </div>
      ) : (
        <div className="space-y-2.5">
          {chapters.map((ch) => (
            <div
              key={ch.id}
              className="studio-card p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
            >
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className="text-xs px-2 py-0.5 rounded font-medium"
                    style={{ backgroundColor: 'var(--accent-soft)', color: 'var(--accent-soft-on)' }}
                  >
                    {ch.arc_number ? `Kısım ${ch.arc_number} · ` : ''}Bölüm {ch.chapter_key}
                  </span>
                  <span
                    className="text-xs px-2 py-0.5 rounded"
                    style={{ backgroundColor: 'var(--surface-alt)', color: 'var(--text-sub)' }}
                  >
                    {STATUS_LABELS[ch.status] || ch.status}
                  </span>
                  {ch.locked_by_name && (
                    <span className="text-xs" style={{ color: 'var(--warning)' }}>
                      Düzenleyen: {ch.locked_by_name}
                    </span>
                  )}
                </div>
                <div className="font-medium text-sm mt-1.5 truncate">
                  {ch.title_tr || ch.source_title_jp || `Bölüm ${ch.chapter_key}`}
                </div>
                <div className="text-xs mt-1 flex flex-wrap gap-3" style={{ color: 'var(--text-muted)' }}>
                  <span>
                    Paragraf: {ch.translation_progress}/{ch.total_paragraphs}
                  </span>
                  <span>
                    Konuşmacı Onayı: {ch.dialogue_approved}/{ch.dialogue_total}
                  </span>
                  {ch.translator_name && <span>Çevirmen: {ch.translator_name}</span>}
                  {ch.wp_post_id && <span style={{ color: 'var(--success)' }}>WP Taslak #{ch.wp_post_id}</span>}
                </div>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <button onClick={() => onOpenEditor(ch.id)} className="studio-btn studio-btn-soft">
                  <Edit3 size={15} /> Editörde Aç
                </button>
                {user?.role === 'admin' && (
                  <button
                    onClick={() => handleDelete(ch.id)}
                    className="studio-btn studio-btn-ghost p-2"
                    title="Bölümü Sil"
                  >
                    <Trash2 size={15} />
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
