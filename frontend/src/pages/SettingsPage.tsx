import { useEffect, useState } from 'react'
import { ArrowDown, ArrowUp, Copy, Key, Plus, Sparkles, Trash2, Users } from 'lucide-react'
import { api, copyToClipboard, User } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { THEMES, ThemeId } from '../theme/themes'

export function SettingsPage() {
  const { user, theme, setTheme, refresh } = useAuth()
  const isAdmin = user?.role === 'admin'

  const [keys, setKeys] = useState<Array<{ id: number; scope: 'shared' | 'personal'; label: string; key_masked: string }>>([])
  const [newKey, setNewKey] = useState('')
  const [newKeyLabel, setNewKeyLabel] = useState('')
  const [newKeyScope, setNewKeyScope] = useState<'personal' | 'shared'>('personal')

  const [models, setModels] = useState<Array<{ id: number; model_name: string; priority: number; rpm_limit: number; is_enabled: boolean }>>([])
  const [newModel, setNewModel] = useState('')
  const [discoverBusy, setDiscoverBusy] = useState(false)

  const [teamUsers, setTeamUsers] = useState<User[]>([])
  const [inviteRole, setInviteRole] = useState('translator')
  const [lastInviteToken, setLastInviteToken] = useState('')

  const [wpUrl, setWpUrl] = useState('')
  const [wpUser, setWpUser] = useState('')
  const [wpPass, setWpPass] = useState('')
  const [wpConfigured, setWpConfigured] = useState(false)
  const [wpNotice, setWpNotice] = useState<{ type: 'ok' | 'err'; text: string } | null>(null)

  const [trSettings, setTrSettings] = useState<{
    batch_chars: number
    batch_size: number
    speaker_window_size: number
    thinking_mode: 'minimal' | 'low' | 'default'
  }>({ batch_chars: 5000, batch_size: 18, speaker_window_size: 80, thinking_mode: 'low' })
  const [trNotice, setTrNotice] = useState('')

  const [notice, setNotice] = useState('')

  const loadAll = async () => {
    const [k, m, wp, tr] = await Promise.all([
      api.listApiKeys(),
      api.listModels(),
      api.getWordPressSettings(),
      api.getTranslationSettings(),
    ])
    setKeys(k)
    setModels(m)
    setWpUrl(wp.site_url || '')
    setWpUser(wp.username || '')
    setWpConfigured(wp.configured)
    setTrSettings(tr)
    if (isAdmin) {
      setTeamUsers(await api.listUsers())
    }
  }

  useEffect(() => {
    loadAll()
  }, [isAdmin])

  const handleAddKey = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newKey.trim()) return
    try {
      await api.addApiKey({ scope: newKeyScope, label: newKeyLabel, api_key: newKey.trim() })
      setNewKey('')
      setNewKeyLabel('')
      setNotice('API anahtarı şifrelenerek kaydedildi.')
      loadAll()
    } catch (err: any) {
      setNotice(err?.message || 'Anahtar eklenemedi.')
    }
  }

  const handleCreateInvite = async () => {
    const res = await api.createInvite({ role: inviteRole, expires_hours: 72 })
    setLastInviteToken(res.token)
    setNotice('Tek kullanımlık davet kodu oluşturuldu.')
  }

  const handleSaveWp = async (e: React.FormEvent) => {
    e.preventDefault()
    setWpNotice(null)
    try {
      await api.saveWordPressSettings({ site_url: wpUrl, username: wpUser, app_password: wpPass || undefined })
      setWpPass('')
      setWpConfigured(true)
      setWpNotice({ type: 'ok', text: 'WordPress bağlantısı kaydedildi.' })
    } catch (err: any) {
      setWpNotice({ type: 'err', text: err?.message || 'WordPress ayarları kaydedilemedi.' })
    }
  }

  const handleTogglePersonalFirst = async () => {
    if (!user) return
    await api.updateProfile({ use_personal_keys_first: !user.use_personal_keys_first })
    await refresh()
  }

  return (
    <div className="max-w-4xl mx-auto p-4 md:p-6 space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Ayarlar & Ekip</h1>
        <p className="text-xs mt-0.5" style={{ color: 'var(--text-muted)' }}>
          Mat renk teması, Gemini API anahtarları{isAdmin ? ', ekip davetleri ve WordPress bağlantısı' : ''}
        </p>
      </div>

      {notice && (
        <div className="p-3 rounded-lg text-xs" style={{ backgroundColor: 'var(--accent-soft)', color: 'var(--accent-soft-on)' }}>
          {notice}
        </div>
      )}

      {/* Matte Theme Selector */}
      <section className="studio-card p-5 space-y-3">
        <h2 className="text-sm font-semibold">Görünüm (Mat Karakter Temaları)</h2>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {(Object.keys(THEMES) as ThemeId[]).map((tid) => {
            const t = THEMES[tid]
            const active = theme === tid
            return (
              <button
                key={tid}
                onClick={() => setTheme(tid)}
                className="p-3 rounded-xl text-left cursor-pointer border transition-colors"
                style={{
                  backgroundColor: active ? 'var(--accent-soft)' : 'var(--surface-alt)',
                  borderColor: active ? 'var(--accent)' : 'var(--divider)',
                }}
              >
                <div className="flex gap-1.5 mb-2">
                  {t.previewDots.map((hex, idx) => (
                    <span key={idx} className="w-3.5 h-3.5 rounded-full inline-block" style={{ backgroundColor: hex }} />
                  ))}
                </div>
                <div className="text-sm font-medium">{t.title}</div>
                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>{t.subtitle}</div>
              </button>
            )
          })}
        </div>
      </section>

      {/* Hybrid API Keys */}
      <section className="studio-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Key size={16} style={{ color: 'var(--accent)' }} />
            <h2 className="text-sm font-semibold">Gemini API Anahtarları</h2>
          </div>
          <label className="flex items-center gap-2 text-xs cursor-pointer" style={{ color: 'var(--text-sub)' }}>
            <input
              type="checkbox"
              checked={Boolean(user?.use_personal_keys_first)}
              onChange={handleTogglePersonalFirst}
            />
            Önce kişisel anahtarımı kullan (kota dolunca ortak havuza geç)
          </label>
        </div>

        <form onSubmit={handleAddKey} className="grid grid-cols-1 sm:grid-cols-4 gap-2.5 items-end">
          <div>
            <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>Kapsam</label>
            <select
              className="studio-input"
              value={newKeyScope}
              onChange={(e) => setNewKeyScope(e.target.value as 'personal' | 'shared')}
            >
              <option value="personal">Kişisel Anahtarım</option>
              {isAdmin && <option value="shared">Ortak Ekip Havuzu (Admin)</option>}
            </select>
          </div>
          <div>
            <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>Etiket</label>
            <input className="studio-input" value={newKeyLabel} onChange={(e) => setNewKeyLabel(e.target.value)} placeholder="Örn: Anahtar #1" />
          </div>
          <div>
            <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>Gemini API Anahtarı</label>
            <input type="password" className="studio-input" value={newKey} onChange={(e) => setNewKey(e.target.value)} placeholder="AIza..." />
          </div>
          <button type="submit" className="studio-btn studio-btn-primary">
            <Plus size={15} /> Ekle
          </button>
        </form>

        <div className="space-y-1.5">
          {keys.length === 0 ? (
            <div className="text-xs" style={{ color: 'var(--text-muted)' }}>Henüz kayıtlı anahtar yok.</div>
          ) : (
            keys.map((k) => (
              <div
                key={k.id}
                className="flex items-center justify-between px-3 py-2 rounded-lg text-xs"
                style={{ backgroundColor: 'var(--surface-alt)' }}
              >
                <div className="flex items-center gap-2.5">
                  <span
                    className="px-2 py-0.5 rounded font-medium"
                    style={{ backgroundColor: 'var(--accent-soft)', color: 'var(--accent-soft-on)' }}
                  >
                    {k.scope === 'shared' ? 'Ortak' : 'Kişisel'}
                  </span>
                  <span className="font-medium">{k.label}</span>
                  <span className="font-mono" style={{ color: 'var(--text-muted)' }}>{k.key_masked}</span>
                </div>
                {(k.scope === 'personal' || isAdmin) && (
                  <button
                    onClick={async () => {
                      await api.deleteApiKey(k.id)
                      loadAll()
                    }}
                    className="studio-btn studio-btn-ghost p-1"
                  >
                    <Trash2 size={14} />
                  </button>
                )}
              </div>
            ))
          )}
        </div>
      </section>

      {/* Translation & Performance Sliders (Admin & Editor) */}
      {(isAdmin || user?.role === 'editor') && (
        <section className="studio-card p-5 space-y-4">
          <div>
            <h2 className="text-sm font-semibold">Çeviri & Performans Ayarları (Hız / Kota Dengesi)</h2>
            <p className="text-[11px] mt-0.5" style={{ color: 'var(--text-muted)' }}>
              Grup boyutunu büyütmek hızı artırır ve günlük API istek kotasını uzatır; özetleme veya atlama görürseniz küçültün.
            </p>
          </div>

          <div className="space-y-4 text-xs">
            <div>
              <div className="flex justify-between mb-1">
                <span style={{ color: 'var(--text-sub)' }}>Çeviri Grup Karakter Sınırı</span>
                <strong style={{ color: 'var(--accent)' }}>{trSettings.batch_chars} karakter</strong>
              </div>
              <input
                type="range"
                min={1500}
                max={10000}
                step={500}
                value={trSettings.batch_chars}
                onChange={(e) => setTrSettings({ ...trSettings, batch_chars: Number(e.target.value) })}
                className="w-full accent-[var(--accent)]"
              />
              <div className="flex justify-between text-[10px]" style={{ color: 'var(--text-muted)' }}>
                <span>1.500 (Güvenli / Yavaş)</span>
                <span>5.000 (Dengeli)</span>
                <span>10.000 (Hızlı / Az Kota)</span>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <div className="flex justify-between mb-1">
                  <span style={{ color: 'var(--text-sub)' }}>Grup Maks. Paragraf</span>
                  <strong style={{ color: 'var(--accent)' }}>{trSettings.batch_size} paragraf</strong>
                </div>
                <input
                  type="range"
                  min={6}
                  max={35}
                  step={1}
                  value={trSettings.batch_size}
                  onChange={(e) => setTrSettings({ ...trSettings, batch_size: Number(e.target.value) })}
                  className="w-full accent-[var(--accent)]"
                />
              </div>

              <div>
                <div className="flex justify-between mb-1">
                  <span style={{ color: 'var(--text-sub)' }}>Konuşmacı Pencere Boyutu</span>
                  <strong style={{ color: 'var(--accent)' }}>{trSettings.speaker_window_size} blok</strong>
                </div>
                <input
                  type="range"
                  min={30}
                  max={120}
                  step={10}
                  value={trSettings.speaker_window_size}
                  onChange={(e) => setTrSettings({ ...trSettings, speaker_window_size: Number(e.target.value) })}
                  className="w-full accent-[var(--accent)]"
                />
              </div>
            </div>

            <div>
              <label className="block mb-1" style={{ color: 'var(--text-sub)' }}>
                Düşünme (Thinking) Seviyesi
              </label>
              <select
                className="studio-input max-w-md"
                value={trSettings.thinking_mode}
                onChange={(e) =>
                  setTrSettings({
                    ...trSettings,
                    thinking_mode: e.target.value as 'minimal' | 'low' | 'default',
                  })
                }
              >
                <option value="low">Düşük — Önerilen (3–4x hızlı, ekonomik, yüksek kalite)</option>
                <option value="minimal">Minimal — En Hızlı (En düşük gecikme ve maliyet)</option>
                <option value="default">Model Varsayılanı — Derin Düşünme (Yavaş, yüksek token)</option>
              </select>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <button
              onClick={async () => {
                setTrNotice('')
                try {
                  await api.saveTranslationSettings(trSettings)
                  setTrNotice('Çeviri & performans ayarları kaydedildi.')
                } catch (err: any) {
                  setTrNotice(err?.message || 'Ayarlar kaydedilemedi.')
                }
              }}
              className="studio-btn studio-btn-primary text-xs"
            >
              Performans Ayarlarını Kaydet
            </button>
            {trNotice && (
              <span className="text-xs" style={{ color: 'var(--success)' }}>
                {trNotice}
              </span>
            )}
          </div>
        </section>
      )}

      {/* Admin-only sections */}
      {isAdmin && (
        <>
          {/* Models */}
          <section className="studio-card p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold">Gemini Model Sırası (Admin)</h2>
                <p className="text-[11px] mt-0.5" style={{ color: 'var(--text-muted)' }}>
                  API üzerinden Free Tier'da açık en yeni ve en akıllı ilk 8 modeli otomatik keşfedip sıralayabilirsiniz.
                </p>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <button
                  disabled={discoverBusy}
                  onClick={async () => {
                    setDiscoverBusy(true)
                    setNotice('')
                    try {
                      const res = await api.discoverModels()
                      setNotice(
                        `${res.probed_count} güncel model tarandı — Free Tier'da aktif en yeni ${res.selected_count} model sıralandı.`
                      )
                      loadAll()
                    } catch (err: any) {
                      setNotice(err?.message || 'Güncel modeller taranamadı.')
                    } finally {
                      setDiscoverBusy(false)
                    }
                  }}
                  className="studio-btn studio-btn-primary text-xs py-1"
                >
                  <Sparkles size={13} /> {discoverBusy ? 'Taranıyor...' : 'Güncel Free-Tier Modelleri Bul (İlk 8)'}
                </button>
                <button
                  onClick={async () => {
                    await api.resetModels()
                    setNotice('Model listesi varsayılan listeye sıfırlandı.')
                    loadAll()
                  }}
                  className="studio-btn studio-btn-ghost text-xs py-1"
                >
                  Varsayılana Sıfırla
                </button>
              </div>
            </div>
            <div className="flex gap-2">
              <input
                className="studio-input max-w-xs"
                value={newModel}
                onChange={(e) => setNewModel(e.target.value)}
                placeholder="gemini-2.5-flash"
              />
              <button
                onClick={async () => {
                  if (!newModel.trim()) return
                  await api.upsertModel({ model_name: newModel.trim(), priority: models.length + 1, rpm_limit: 10, is_enabled: true })
                  setNewModel('')
                  loadAll()
                }}
                className="studio-btn studio-btn-soft"
              >
                Model Ekle
              </button>
            </div>
            <div className="space-y-1.5">
              {models.map((m, idx) => (
                <div key={m.id} className="flex items-center justify-between px-3 py-2 rounded-lg text-xs" style={{ backgroundColor: 'var(--surface-alt)' }}>
                  <span className="font-mono">#{idx + 1} · {m.model_name}</span>
                  <div className="flex items-center gap-1">
                    <button
                      disabled={idx === 0}
                      title="Önceliği Artır (Yukarı Taşı)"
                      onClick={async () => {
                        const prev = models[idx - 1]
                        await Promise.all([
                          api.upsertModel({ model_name: m.model_name, priority: prev.priority, rpm_limit: m.rpm_limit, is_enabled: m.is_enabled }),
                          api.upsertModel({ model_name: prev.model_name, priority: m.priority, rpm_limit: prev.rpm_limit, is_enabled: prev.is_enabled }),
                        ])
                        loadAll()
                      }}
                      className="studio-btn studio-btn-ghost p-1"
                    >
                      <ArrowUp size={13} />
                    </button>
                    <button
                      disabled={idx === models.length - 1}
                      title="Önceliği Azalt (Aşağı Taşı)"
                      onClick={async () => {
                        const next = models[idx + 1]
                        await Promise.all([
                          api.upsertModel({ model_name: m.model_name, priority: next.priority, rpm_limit: m.rpm_limit, is_enabled: m.is_enabled }),
                          api.upsertModel({ model_name: next.model_name, priority: m.priority, rpm_limit: next.rpm_limit, is_enabled: next.is_enabled }),
                        ])
                        loadAll()
                      }}
                      className="studio-btn studio-btn-ghost p-1"
                    >
                      <ArrowDown size={13} />
                    </button>
                    <button
                      onClick={async () => {
                        await api.deleteModel(m.id)
                        loadAll()
                      }}
                      className="studio-btn studio-btn-ghost p-1"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* Team & Invites */}
          <section className="studio-card p-5 space-y-4">
            <div className="flex items-center gap-2">
              <Users size={16} style={{ color: 'var(--accent)' }} />
              <h2 className="text-sm font-semibold">Ekip Yönetimi & Davet Kodu</h2>
            </div>

            <div className="flex flex-wrap gap-2 items-center">
              <select className="studio-input w-auto" value={inviteRole} onChange={(e) => setInviteRole(e.target.value)}>
                <option value="translator">Çevirmen</option>
                <option value="editor">Editör</option>
                <option value="admin">Admin</option>
              </select>
              <button onClick={handleCreateInvite} className="studio-btn studio-btn-primary">
                Tek Kullanımlık Davet Kodu Üret
              </button>
            </div>

            {lastInviteToken && (
              <div className="p-3 rounded-lg flex flex-wrap items-center justify-between gap-2 text-xs" style={{ backgroundColor: 'var(--bg)' }}>
                <span className="font-mono break-all">
                  {window.location.origin}/?invite={lastInviteToken}
                </span>
                <button
                  onClick={async () => {
                    const ok = await copyToClipboard(`${window.location.origin}/?invite=${lastInviteToken}`)
                    setNotice(ok ? 'Davet bağlantısı panoya kopyalandı.' : 'Kopyalanamadı, bağlantıyı elle seçin.')
                  }}
                  className="studio-btn studio-btn-soft text-xs py-1"
                >
                  <Copy size={13} /> Linki Kopyala
                </button>
              </div>
            )}

            <div className="space-y-1.5">
              {teamUsers.map((u) => (
                <div key={u.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg text-xs" style={{ backgroundColor: 'var(--surface-alt)' }}>
                  <div>
                    <span className="font-medium">{u.display_name}</span>{' '}
                    <span style={{ color: 'var(--text-muted)' }}>@{u.username}</span>
                  </div>
                  <select
                    className="studio-input w-auto py-1 text-xs"
                    value={u.role}
                    disabled={u.id === user?.id}
                    title={u.id === user?.id ? 'Kendi rolünüzü değiştiremezsiniz' : undefined}
                    onChange={async (e) => {
                      try {
                        await api.updateUserRole(u.id, { role: e.target.value })
                        loadAll()
                      } catch (err: any) {
                        setNotice(err?.message || 'Rol güncellenemedi.')
                      }
                    }}
                  >
                    <option value="translator">Çevirmen</option>
                    <option value="editor">Editör</option>
                    <option value="admin">Admin</option>
                  </select>
                </div>
              ))}
            </div>
          </section>

          {/* WordPress Connection */}
          <section className="studio-card p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">WordPress Taslak Bağlantısı (Opsiyonel)</h2>
              <span className="text-xs" style={{ color: wpConfigured ? 'var(--success)' : 'var(--text-muted)' }}>
                {wpConfigured ? 'Yapılandırıldı' : 'Bağlı değil'}
              </span>
            </div>
            <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
              Yalnız HTTPS desteklenir. Gönderilen bölümler sitede doğrudan yayınlanmaz, <strong>Taslak (Draft)</strong> olarak kaydedilir.
            </p>
            <form onSubmit={handleSaveWp} className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <input className="studio-input" value={wpUrl} onChange={(e) => setWpUrl(e.target.value)} placeholder="https://www.rezeroturkce.com" />
              <input className="studio-input" value={wpUser} onChange={(e) => setWpUser(e.target.value)} placeholder="WP Kullanıcı Adı" />
              <input type="password" className="studio-input" value={wpPass} onChange={(e) => setWpPass(e.target.value)} placeholder="WP Application Password" />
              <button type="submit" className="studio-btn studio-btn-primary sm:col-span-3 sm:w-fit">
                WordPress Ayarlarını Kaydet
              </button>
            </form>
            {wpNotice && (
              <div
                className="p-2.5 rounded-lg text-xs"
                style={{
                  backgroundColor: wpNotice.type === 'err' ? 'var(--danger-bg)' : 'var(--accent-soft)',
                  color: wpNotice.type === 'err' ? 'var(--danger-on)' : 'var(--accent-soft-on)',
                }}
              >
                {wpNotice.text}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  )
}
