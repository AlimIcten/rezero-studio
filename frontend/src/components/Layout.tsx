import React, { useState } from 'react'
import {
  BookOpen,
  BookText,
  Languages,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'

export type NavTab = 'chapters' | 'translate' | 'glossary' | 'settings'

const ROLE_LABELS: Record<string, string> = {
  admin: 'Admin',
  editor: 'Editör',
  translator: 'Çevirmen',
}

interface LayoutProps {
  activeTab: NavTab
  onSelectTab: (tab: NavTab) => void
  children: React.ReactNode
}

export function Layout({ activeTab, onSelectTab, children }: LayoutProps) {
  const { user, logout } = useAuth()
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    return localStorage.getItem('rezero_sidebar_collapsed') === '1'
  })

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev
      localStorage.setItem('rezero_sidebar_collapsed', next ? '1' : '0')
      return next
    })
  }

  const navItems: Array<{ id: NavTab; label: string; icon: React.ReactNode }> = [
    { id: 'chapters', label: 'Bölümler', icon: <BookOpen size={18} /> },
    { id: 'translate', label: 'Yeni Çeviri', icon: <Languages size={18} /> },
    { id: 'glossary', label: 'Sözlük', icon: <BookText size={18} /> },
    { id: 'settings', label: 'Ayarlar', icon: <Settings size={18} /> },
  ]

  return (
    <div
      className="h-screen overflow-hidden flex flex-col md:flex-row"
      style={{ backgroundColor: 'var(--bg)', color: 'var(--text)' }}
    >
      {/* Desktop Independent Collapsible Sidebar */}
      <aside
        className={`hidden md:flex md:flex-col shrink-0 h-screen overflow-y-auto border-r transition-all duration-200 ${
          collapsed ? 'w-14 px-2 py-3 items-center' : 'w-56 p-4'
        }`}
        style={{ backgroundColor: 'var(--surface)', borderColor: 'var(--divider)' }}
      >
        <div
          className={`mb-5 flex items-center ${
            collapsed ? 'justify-center' : 'justify-between px-1'
          }`}
        >
          {!collapsed && (
            <div className="min-w-0">
              <div className="text-base font-semibold tracking-tight truncate" style={{ color: 'var(--accent)' }}>
                Re:Zero Studio
              </div>
              <div className="text-xs mt-0.5 truncate" style={{ color: 'var(--text-muted)' }}>
                Çeviri & Editörlük
              </div>
            </div>
          )}
          <button
            onClick={toggleCollapsed}
            title={collapsed ? 'Menüyü Genişlet' : 'Menüyü Daralt'}
            className="p-1.5 rounded-lg cursor-pointer transition-colors"
            style={{ color: 'var(--text-muted)' }}
          >
            {collapsed ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
          </button>
        </div>

        <nav className={`flex-1 space-y-1 ${collapsed ? 'w-full flex flex-col items-center' : ''}`}>
          {navItems.map((item) => {
            const active = activeTab === item.id
            return (
              <button
                key={item.id}
                onClick={() => onSelectTab(item.id)}
                title={collapsed ? item.label : undefined}
                className={`flex items-center rounded-lg text-sm font-medium cursor-pointer transition-colors ${
                  collapsed ? 'justify-center w-10 h-10' : 'w-full gap-2.5 px-3 py-2.5'
                }`}
                style={{
                  backgroundColor: active ? 'var(--accent-soft)' : 'transparent',
                  color: active ? 'var(--accent-soft-on)' : 'var(--text-sub)',
                }}
              >
                {item.icon}
                {!collapsed && <span className="truncate">{item.label}</span>}
              </button>
            )
          })}
        </nav>

        {user && (
          <div
            className={`pt-3 mt-4 border-t flex items-center ${
              collapsed ? 'justify-center w-full' : 'justify-between gap-2'
            }`}
            style={{ borderColor: 'var(--divider)' }}
          >
            {!collapsed && (
              <div className="min-w-0">
                <div className="text-sm font-medium truncate">{user.display_name}</div>
                <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
                  {ROLE_LABELS[user.role] || user.role}
                </div>
              </div>
            )}
            <button
              onClick={logout}
              title="Çıkış Yap"
              className="studio-btn studio-btn-ghost p-2"
            >
              <LogOut size={16} />
            </button>
          </div>
        )}
      </aside>

      {/* Mobile Top Bar */}
      <header
        className="md:hidden shrink-0 flex items-center justify-between px-4 py-3 border-b z-20"
        style={{ backgroundColor: 'var(--surface)', borderColor: 'var(--divider)' }}
      >
        <span className="font-semibold text-sm" style={{ color: 'var(--accent)' }}>
          Re:Zero Studio
        </span>
        {user && (
          <div className="flex items-center gap-2 text-xs" style={{ color: 'var(--text-sub)' }}>
            <span>{user.display_name}</span>
            <button onClick={logout} className="p-1.5 rounded" style={{ color: 'var(--text-muted)' }}>
              <LogOut size={15} />
            </button>
          </div>
        )}
      </header>

      {/* Independent Scrollable Main Content */}
      <main className="flex-1 min-w-0 h-full overflow-y-auto pb-20 md:pb-12">{children}</main>

      {/* Mobile Bottom Nav */}
      <nav
        className="md:hidden fixed bottom-0 inset-x-0 z-20 flex justify-around py-2 border-t"
        style={{ backgroundColor: 'var(--surface)', borderColor: 'var(--divider)' }}
      >
        {navItems.map((item) => {
          const active = activeTab === item.id
          return (
            <button
              key={item.id}
              onClick={() => onSelectTab(item.id)}
              className="flex flex-col items-center gap-0.5 px-3 py-1 rounded-lg text-xs"
              style={{
                color: active ? 'var(--accent)' : 'var(--text-muted)',
                fontWeight: active ? 600 : 400,
              }}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          )
        })}
      </nav>
    </div>
  )
}
