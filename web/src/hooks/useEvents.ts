import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { systemNotify } from '../lib/notifications'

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
          return root === 'dashboard' || root === 'stories' || root === 'series' || root === 'interviews' || root === 'workers'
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
      if (event.type.startsWith('series.')) {
        const series = event.entity_id.slice(0, 8)
        const go = () => navigate(`/series/${series}`)
        const open = { label: 'Abrir', onClick: go }
        const say = (title: string, kind: 'success' | 'error' = 'success', description = series) => {
          toast[kind](title, { description, action: open })
          systemNotify(title, description, go)
        }
        if (event.type === 'series.bible.completed') say('Bíblia pronta para sua aprovação')
        if (event.type === 'series.bible.failed') say('A bíblia não pôde ser escrita', 'error', String(event.payload.error ?? series))
        if (event.type === 'series.proposal.completed') say('Proposta de ajuste do arco pronta')
        if (event.type === 'series.proposal.failed') say('A proposta de ajuste não pôde ser feita', 'error', String(event.payload.error ?? series))
        return
      }
      const short = event.story_id.slice(0, 8)
      const go = () => navigate(`/historias/${short}`)
      const open = { label: 'Abrir', onClick: go }
      if (event.type === 'story.awaiting_approval') {
        const title = WAITING[String(event.payload.stage)] ?? 'Esperando sua aprovação'
        toast(title, { description: short, action: open })
        systemNotify(title, short, go)
      } else if (event.type === 'story.budget.exceeded') {
        toast.warning('Orçamento atingido', { description: short, action: open })
        systemNotify('Orçamento atingido', short, go)
      } else if (event.type === 'story.failed') {
        toast.error('A produção parou por um erro', { description: short, action: open })
        systemNotify('A produção parou por um erro', short, go)
      }
    }

    return () => {
      source.close()
      window.clearTimeout(timer.current)
    }
  }, [qc, navigate])

  return { connected }
}
