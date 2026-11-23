import { Badge } from './ui/badge'

const STATUS: Record<string, { label: string; tone: 'running' | 'waiting' | 'failed' | 'done' | 'warning' }> = {
  running: { label: 'Em andamento', tone: 'running' },
  awaiting_approval: { label: 'Esperando você', tone: 'waiting' },
  failed: { label: 'Falhou', tone: 'failed' },
  done: { label: 'Pronto', tone: 'done' },
}

export function StatusBadge({ status, reason }: { status: string; reason?: string }) {
  if (status === 'failed' && reason?.startsWith('Orçamento atingido')) {
    return <Badge tone="warning">Orçamento atingido</Badge>
  }
  const s = STATUS[status] ?? { label: status, tone: 'running' as const }
  return <Badge tone={s.tone}>{s.label}</Badge>
}
