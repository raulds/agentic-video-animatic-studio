import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'

export type StudioEvent = {
  stream_id: string
  id: string
  type: string
  story_id: string
  entity_id: string
  payload: Record<string, unknown>
  ts: string
}

const WAITING: Record<string, string> = {
  script: 'Roteiro pronto para sua aprovação',
  art: 'Arte pronta para sua aprovação',
  rendering: 'Vídeo pronto para sua aprovação',
}

/**
 * Uma conexão SSE para o app inteiro. Cada evento invalida as consultas da história dele (o
 * TanStack Query recarrega o que está na tela) e alguns viram avisos. As invalidações são
 * agrupadas a cada 400 ms, porque a produção solta dezenas de eventos por minuto.
 */
export function useEvents(): { connected: boolean } {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [connected, setConnected] = useState(false)
  const pending = useRef(new Set<string>())
  const timer = useRef<number | undefined>(undefined)

  useEffect(() => {
    const source = new EventSource('/api/events/stream')
    const flush = () => {
      const ids = [...pending.current]
      pending.current.clear()
      timer.current = undefined
      qc.invalidateQueries({
        predicate: (q) => {
          const [root, ref] = q.queryKey as [string, string?]
          if (root === 'story' && typeof ref === 'string') return ids.some((id) => id.startsWith(ref))
          return root === 'dashboard' || root === 'stories' || root === 'series' || root === 'interviews'
        },
      })
    }
    source.onopen = () => setConnected(true)
    source.onerror = () => setConnected(false)
    source.addEventListener('studio', (message) => {
      const event = JSON.parse((message as MessageEvent).data) as StudioEvent
      if (event.story_id) pending.current.add(event.story_id)
      timer.current ??= window.setTimeout(flush, 400)
      notify(event)
    })

    function notify(event: StudioEvent) {
      if (event.type.startsWith('series.bible.')) {
        const series = event.entity_id.slice(0, 8)
        const open = { label: 'Abrir', onClick: () => navigate(`/series/${series}`) }
        if (event.type === 'series.bible.completed') toast.success('Bíblia pronta para sua aprovação', { description: series, action: open })
        if (event.type === 'series.bible.failed') toast.error('A bíblia não pôde ser escrita', { description: String(event.payload.error ?? ''), action: open })
        return
      }
      const short = event.story_id.slice(0, 8)
      const open = { label: 'Abrir', onClick: () => navigate(`/historias/${short}`) }
      if (event.type === 'story.awaiting_approval') {
        toast(WAITING[String(event.payload.stage)] ?? 'Esperando sua aprovação', { description: short, action: open })
      } else if (event.type === 'story.budget.exceeded') {
        toast.warning('Orçamento atingido', { description: short, action: open })
      } else if (event.type === 'story.failed') {
        toast.error('A produção parou por um erro', { description: short, action: open })
      }
    }

    return () => {
      source.close()
      window.clearTimeout(timer.current)
    }
  }, [qc, navigate])

  return { connected }
}
