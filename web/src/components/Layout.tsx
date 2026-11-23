import { Plus } from 'lucide-react'
import { useState } from 'react'
import { Link, NavLink, Outlet } from 'react-router'
import { useDashboard, useHealth } from '../api/hooks'
import { useEvents } from '../hooks/useEvents'
import { cn } from '../lib/utils'
import { QuickStoryDialog } from './QuickStoryDialog'
import { SystemIndicator } from './SystemIndicator'
import { Button } from './ui/button'

const NAV = [
  { to: '/', label: 'Painel', end: true },
  { to: '/historias', label: 'Histórias' },
  { to: '/series', label: 'Séries' },
]

export function Layout() {
  const { connected } = useEvents()
  const dashboard = useDashboard()
  const health = useHealth()
  const [newOpen, setNewOpen] = useState(false)
  const waiting = dashboard.data?.waiting.length ?? 0

  return (
    <div className="min-h-full">
      <header className="sticky top-0 z-20 border-b border-zinc-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-7xl items-center gap-4 px-4">
          <Link to="/" className="flex items-center gap-2 font-semibold">
            <img src="/favicon.svg" alt="" className="size-6" /> Revisio Studio
          </Link>
          <nav className="flex items-center gap-1">
            {NAV.map((item) => (
              <NavLink key={item.to} to={item.to} end={item.end}
                className={({ isActive }) => cn('rounded-md px-3 py-1.5 text-sm text-zinc-600 hover:bg-zinc-100',
                  isActive && 'bg-zinc-100 font-medium text-zinc-900')}>
                {item.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            {health.data?.fake_models ? (
              <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">Modo de teste</span>
            ) : null}
            {!connected ? <span className="text-xs text-zinc-500">Reconectando…</span> : null}
            <Link to="/#esperando" className={cn('rounded-md px-3 py-1.5 text-sm',
              waiting ? 'bg-indigo-600 font-medium text-white hover:bg-indigo-700' : 'text-zinc-500 hover:bg-zinc-100')}>
              Esperando você ({waiting})
            </Link>
            <SystemIndicator />
            <Button onClick={() => setNewOpen(true)}><Plus /> Nova história</Button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6">
        <Outlet />
      </main>
      <QuickStoryDialog open={newOpen} onOpenChange={setNewOpen} />
    </div>
  )
}
