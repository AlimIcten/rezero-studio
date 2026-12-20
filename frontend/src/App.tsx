import { useEffect, useState } from 'react'
import { AuthProvider, useAuth } from './context/AuthContext'
import { Layout, NavTab } from './components/Layout'
import { AuthPage } from './pages/AuthPage'
import { ChaptersPage } from './pages/ChaptersPage'
import { TranslatePage } from './pages/TranslatePage'
import { EditorPage } from './pages/EditorPage'
import { GlossaryPage } from './pages/GlossaryPage'
import { SettingsPage } from './pages/SettingsPage'

function StudioShell() {
  const { user, needsSetup, loading } = useAuth()
  const [activeTab, setActiveTab] = useState<NavTab>('chapters')
  const [editingChapterId, setEditingChapterId] = useState<number | null>(null)

  // Reset active editor/tab state whenever authenticated user changes (e.g. logout -> another user login)
  useEffect(() => {
    setEditingChapterId(null)
    setActiveTab('chapters')
  }, [user?.id])

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center text-sm" style={{ backgroundColor: 'var(--bg)', color: 'var(--text-muted)' }}>
        Re:Zero Studio yükleniyor...
      </div>
    )
  }

  if (needsSetup || !user) {
    return <AuthPage />
  }

  return (
    <Layout
      activeTab={activeTab}
      onSelectTab={(tab) => {
        setEditingChapterId(null)
        setActiveTab(tab)
      }}
    >
      {editingChapterId !== null ? (
        <EditorPage chapterId={editingChapterId} onBack={() => setEditingChapterId(null)} />
      ) : activeTab === 'chapters' ? (
        <ChaptersPage
          onOpenEditor={(id) => setEditingChapterId(id)}
          onNewTranslation={() => setActiveTab('translate')}
        />
      ) : activeTab === 'translate' ? (
        <TranslatePage
          onOpenEditor={(id) => {
            setActiveTab('chapters')
            setEditingChapterId(id)
          }}
        />
      ) : activeTab === 'glossary' ? (
        <GlossaryPage />
      ) : (
        <SettingsPage />
      )}
    </Layout>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <StudioShell />
    </AuthProvider>
  )
}
