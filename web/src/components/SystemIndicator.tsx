import { Copy } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { useHealth } from '../api/hooks'
import { cn } from '../lib/utils'

const COMMAND = 'uv run studio up --web'
const LABELS: [string, string][] = [
  ['postgres', 'Postgres'], ['redis', 'Redis'], ['orchestrator', 'Orquestrador'], ['workers', 'Workers'],
  ['gemini', 'Gemini'], ['freesound', 'Freesound'],
]

/** Bolinha verde, amarela ou vermelha com o detalhe de cada serviço ao clicar. */
export function SystemIndicator() {
  const { data, isError } = useHealth()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])
  const level = isError ? 'red' : (data?.level ?? 'yellow')
  const message = isError ? 'API fora do ar' : (data?.message ?? 'Verificando…')

  return (
    <div className="relative" ref={ref}>
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-2 rounded-md px-2 py-1 text-sm text-zinc-600 hover:bg-zinc-100"
      >
        <span className={cn('size-2.5 rounded-full', {
          'bg-emerald-500': level === 'green', 'bg-amber-500': level === 'yellow', 'bg-red-500': level === 'red',
        })} />
        Sistema
      </button>
      {open ? (
        <div className="absolute right-0 z-30 mt-2 w-80 rounded-lg border border-zinc-200 bg-white p-3 text-sm shadow-lg">
          <p className="mb-2 font-medium">{message}</p>
          {data ? (
            <ul className="space-y-1.5">
              {LABELS.map(([key, label]) => {
                const st = data[key as keyof typeof data] as { ok: boolean; detail: string }
                return (
                  <li key={key} className="flex items-start gap-2">
                    <span className={cn('mt-1.5 size-2 shrink-0 rounded-full', st.ok ? 'bg-emerald-500' : 'bg-zinc-300')} />
                    <span><span className="font-medium">{label}:</span> <span className="text-zinc-600">{st.detail}</span></span>
                  </li>
                )
              })}
            </ul>
          ) : null}
          {level === 'red' ? (
            <button
              className="mt-3 flex w-full items-center justify-between rounded-md bg-zinc-900 px-3 py-2 font-mono text-xs text-white"
              onClick={() => navigator.clipboard.writeText(COMMAND).then(() => toast.success('Comando copiado'))}
            >
              {COMMAND} <Copy className="size-3.5" />
            </button>
          ) : null}
          {data?.fake_models ? <p className="mt-3 text-xs text-amber-700">Modo de teste: nenhuma chamada ao Gemini.</p> : null}
          <Link to="/workers" onClick={() => setOpen(false)} className="mt-3 block text-xs text-indigo-700 hover:underline">
            Ver workers, filas e falhas →
          </Link>
        </div>
      ) : null}
    </div>
  )
}
