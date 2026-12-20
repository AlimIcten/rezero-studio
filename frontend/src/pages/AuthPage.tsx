import React, { useState } from 'react'
import { api } from '../api/client'
import { useAuth } from '../context/AuthContext'

export function AuthPage() {
  const { needsSetup, refresh } = useAuth()
  const inviteParam = new URLSearchParams(window.location.search).get('invite') || ''
  const [mode, setMode] = useState<'login' | 'invite'>(inviteParam ? 'invite' : 'login')
  const [username, setUsername] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [password, setPassword] = useState('')
  const [inviteToken, setInviteToken] = useState(inviteParam)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      if (needsSetup) {
        await api.setup({ username, display_name: displayName || username, password })
      } else if (mode === 'invite') {
        await api.registerInvite({
          token: inviteToken,
          username,
          display_name: displayName || username,
          password,
        })
        window.history.replaceState({}, '', '/')
      } else {
        await api.login({ username, password })
      }
      await refresh()
    } catch (err: any) {
      setError(err?.message || 'İşlem başarısız oldu.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4" style={{ backgroundColor: 'var(--bg)' }}>
      <div className="studio-card w-full max-w-md p-6">
        <h1 className="text-xl font-semibold" style={{ color: 'var(--accent)' }}>
          Re:Zero Studio
        </h1>
        <p className="text-sm mt-1 mb-5" style={{ color: 'var(--text-sub)' }}>
          {needsSetup
            ? 'İlk kurulum: Yönetici (Admin) hesabını oluşturun.'
            : mode === 'invite'
              ? 'Davet kodu ile ekip hesabınızı oluşturun.'
              : 'Çeviri stüdyosuna giriş yapın.'}
        </p>

        {!needsSetup && (
          <div className="flex gap-2 mb-4">
            <button
              type="button"
              onClick={() => setMode('login')}
              className={`studio-btn flex-1 ${mode === 'login' ? 'studio-btn-soft' : 'studio-btn-ghost'}`}
            >
              Giriş Yap
            </button>
            <button
              type="button"
              onClick={() => setMode('invite')}
              className={`studio-btn flex-1 ${mode === 'invite' ? 'studio-btn-soft' : 'studio-btn-ghost'}`}
            >
              Davet Koduyla Katıl
            </button>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          {!needsSetup && mode === 'invite' && (
            <div>
              <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>
                Davet Kodu
              </label>
              <input
                className="studio-input"
                value={inviteToken}
                onChange={(e) => setInviteToken(e.target.value)}
                required
                placeholder="Admin tarafından verilen kod"
              />
            </div>
          )}

          <div>
            <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>
              Kullanıcı Adı
            </label>
            <input
              className="studio-input"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
              minLength={3}
              autoComplete="username"
              placeholder="Kullanıcı adınızı girin"
            />
          </div>

          {(needsSetup || mode === 'invite') && (
            <div>
              <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>
                Görünen İsim (Çevirmen Adı)
              </label>
              <input
                className="studio-input"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                required
                placeholder="Görünen adınızı girin"
              />
            </div>
          )}

          <div>
            <label className="block text-xs mb-1" style={{ color: 'var(--text-sub)' }}>
              Şifre
            </label>
            <input
              type="password"
              className="studio-input"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={8}
              autoComplete={needsSetup || mode === 'invite' ? 'new-password' : 'current-password'}
              placeholder="Şifrenizi girin"
            />
          </div>

          {error && (
            <div className="p-2.5 rounded-lg text-xs" style={{ backgroundColor: 'var(--danger-bg)', color: 'var(--danger-on)' }}>
              {error}
            </div>
          )}

          <button type="submit" disabled={busy} className="studio-btn studio-btn-primary w-full py-2.5">
            {busy ? 'İşleniyor...' : needsSetup ? 'Yönetici Hesabını Oluştur' : mode === 'invite' ? 'Kaydı Tamamla' : 'Giriş Yap'}
          </button>
        </form>
      </div>
    </div>
  )
}
