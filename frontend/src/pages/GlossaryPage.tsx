import { useEffect, useState } from 'react'
import { Check, Download, Plus, Search, Trash2 } from 'lucide-react'
import { api, GlossaryTerm } from '../api/client'
import { useAuth } from '../context/AuthContext'

export function GlossaryPage() {
  const { user } = useAuth()
  const [q, setQ] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [category, setCategory] = useState('all')
  const [page, setPage] = useState(1)
  const [items, setItems] = useState<GlossaryTerm[]>([])
  const [total, setTotal] = useState(0)
  const [categories, setCategories] = useState<string[]>([])
  const [counts, setCounts] = useState({ total: 0, unverified: 0, verified: 0, edited: 0 })
  const [loading, setLoading] = useState(true)

  const [newJp, setNewJp] = useState('')
  const [newTr, setNewTr] = useState('')
  const [newCat, setNewCat] = useState('characters')
  const [editingId, setEditingId] = useState<number | null>(null)
  const [editTr, setEditTr] = useState('')
  const [editNotes, setEditNotes] = useState('')
  const [msg, setMsg] = useState('')

  const load = async (p = page) => {
    setLoading(true)
    try {
      const res = await api.listGlossary({ q, status: statusFilter, category, page: p, page_size: 50 })
      setItems(res.items)
      setTotal(res.total)
      setCategories(res.categories)
      setCounts(res.counts)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    setPage(1)
    load(1)
  }, [q, statusFilter, category])

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newJp.trim() || !newTr.trim()) return
    try {
      await api.createGlossaryTerm({ jp_term: newJp.trim(), tr_term: newTr.trim(), category: newCat })
      setNewJp('')
      setNewTr('')
      setMsg('Yeni terim eklendi.')
      load(1)
    } catch (err: any) {
      setMsg(err?.message || 'Eklenemedi.')
    }
  }

  const handleVerify = async (id: number) => {
    await api.verifyGlossaryTerm(id)
    load(page)
  }

  const handleSaveEdit = async (id: number) => {
    await api.updateGlossaryTerm(id, { tr_term: editTr, notes: editNotes })
    setEditingId(null)
    load(page)
  }

  const handleDelete = async (id: number) => {
    if (!confirm('Bu sözlük terimini silmek istiyor musunuz?')) return
    await api.deleteGlossaryTerm(id)
    load(page)
  }

  const handleExport = async () => {
    const data = await api.exportGlossary()
    const blob = new Blob([JSON.stringify(data.terms, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'rezero_studio_glossary.json'
    a.click()
    URL.revokeObjectURL(url)
  }

  const totalPages = Math.max(1, Math.ceil(total / 50))

  return (
    <div className="max-w-5xl mx-auto p-4 md:p-6 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Sözlük ({counts.total})</h1>
          <p className="text-xs mt-0.5" style={{ color: 'var(--text-muted)' }}>
            Doğrulanmamış: {counts.unverified} · Onaylı: {counts.verified} · Düzenlenen: {counts.edited}
          </p>
        </div>
        <button onClick={handleExport} className="studio-btn studio-btn-ghost">
          <Download size={15} /> JSON Dışa Aktar
        </button>
      </div>

      {/* Add new term */}
      <form onSubmit={handleAdd} className="studio-card p-4 grid grid-cols-1 sm:grid-cols-4 gap-2.5 items-end">
        <div>
          <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>Japonca Terim</label>
          <input className="studio-input" value={newJp} onChange={(e) => setNewJp(e.target.value)} placeholder="Japonca terim" />
        </div>
        <div>
          <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>Türkçe Karşılık</label>
          <input className="studio-input" value={newTr} onChange={(e) => setNewTr(e.target.value)} placeholder="Türkçe karşılık" />
        </div>
        <div>
          <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>Kategori</label>
          <input className="studio-input" value={newCat} onChange={(e) => setNewCat(e.target.value)} placeholder="Kategori (örn: characters, places)" />
        </div>
        <button type="submit" className="studio-btn studio-btn-primary">
          <Plus size={15} /> Terim Ekle
        </button>
      </form>

      {msg && (
        <div className="text-xs px-3 py-2 rounded-lg" style={{ backgroundColor: 'var(--accent-soft)', color: 'var(--accent-soft-on)' }}>
          {msg}
        </div>
      )}

      {/* Search & Filters */}
      <div className="flex flex-wrap gap-2.5 items-center">
        <div className="relative flex-1 min-w-[200px]">
          <Search size={15} className="absolute left-3 top-2.5" style={{ color: 'var(--text-muted)' }} />
          <input
            className="studio-input pl-9"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Japonca veya Türkçe ara..."
          />
        </div>
        <select className="studio-input w-auto" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="all">Tüm Durumlar</option>
          <option value="unverified">Doğrulanmamış</option>
          <option value="verified">Onaylı</option>
          <option value="edited">Düzenlenen</option>
        </select>
        <select className="studio-input w-auto" value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="all">Tüm Kategoriler</option>
          {categories.map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>
      </div>

      {/* Table */}
      <div className="studio-card overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-sm" style={{ color: 'var(--text-muted)' }}>Yükleniyor...</div>
        ) : (
          <div className="divide-y" style={{ borderColor: 'var(--divider)' }}>
            {items.map((t) => (
              <div key={t.id} className="p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-sm">{t.jp_term}</span>
                    <span style={{ color: 'var(--text-muted)' }}>→</span>
                    {editingId === t.id ? (
                      <div className="flex flex-wrap gap-1.5 items-center flex-1">
                        <input className="studio-input py-1 text-xs max-w-xs" value={editTr} onChange={(e) => setEditTr(e.target.value)} />
                        <input className="studio-input py-1 text-xs max-w-xs" value={editNotes} onChange={(e) => setEditNotes(e.target.value)} placeholder="Not (opsiyonel)" />
                        <button onClick={() => handleSaveEdit(t.id)} className="studio-btn studio-btn-primary text-xs py-1">Kaydet</button>
                        <button onClick={() => setEditingId(null)} className="studio-btn studio-btn-ghost text-xs py-1">İptal</button>
                      </div>
                    ) : (
                      <span className="text-sm font-medium" style={{ color: 'var(--accent)' }}>{t.tr_term}</span>
                    )}
                  </div>
                  <div className="text-xs mt-1 flex gap-2" style={{ color: 'var(--text-muted)' }}>
                    <span>{t.category}</span>
                    <span>·</span>
                    <span style={{ color: t.status === 'verified' ? 'var(--success)' : t.status === 'edited' ? 'var(--warning)' : 'var(--text-muted)' }}>
                      {t.status === 'verified' ? 'Onaylı' : t.status === 'edited' ? 'Düzenlendi' : 'Doğrulanmamış'}
                    </span>
                    {t.notes && <span>· {t.notes}</span>}
                  </div>
                </div>

                {editingId !== t.id && (
                  <div className="flex items-center gap-1.5 shrink-0">
                    {t.status !== 'verified' && (
                      <button onClick={() => handleVerify(t.id)} className="studio-btn studio-btn-soft text-xs py-1 px-2.5">
                        <Check size={13} /> Onayla
                      </button>
                    )}
                    <button
                      onClick={() => {
                        setEditingId(t.id)
                        setEditTr(t.tr_term)
                        setEditNotes(t.notes || '')
                      }}
                      className="studio-btn studio-btn-ghost text-xs py-1 px-2.5"
                    >
                      Düzenle
                    </button>
                    {user?.role === 'admin' && (
                      <button onClick={() => handleDelete(t.id)} className="studio-btn studio-btn-ghost p-1.5" title="Sil">
                        <Trash2 size={14} />
                      </button>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Pagination */}
      <div className="flex items-center justify-between text-xs">
        <span style={{ color: 'var(--text-muted)' }}>
          Sayfa {page} / {totalPages} (Toplam {total} sonuç)
        </span>
        <div className="flex gap-2">
          <button
            className="studio-btn studio-btn-ghost text-xs py-1"
            disabled={page <= 1}
            onClick={() => {
              const p = page - 1
              setPage(p)
              load(p)
            }}
          >
            Önceki
          </button>
          <button
            className="studio-btn studio-btn-ghost text-xs py-1"
            disabled={page >= totalPages}
            onClick={() => {
              const p = page + 1
              setPage(p)
              load(p)
            }}
          >
            Sonraki
          </button>
        </div>
      </div>
    </div>
  )
}
