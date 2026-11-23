import { GitCompare, History, RotateCcw } from 'lucide-react'
import { Fragment, useState, type ReactNode } from 'react'
import Markdown from 'react-markdown'
import type { DiffEntry, SeriesDetail } from '../../api/client'
import { useBibleDiff, useBibleVersion, useBibleVersions, useRestoreBible } from '../../api/hooks'
import { Empty, Loading } from '../../components/States'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Dialog, DialogContent } from '../../components/ui/dialog'
import { formatDateTime } from '../../lib/utils'
import { Missing } from './BibleTabs'

export const MARKDOWN = 'max-w-none text-sm [&_h1]:text-lg [&_h1]:font-semibold [&_h2]:mt-6 [&_h2]:text-base [&_h2]:font-semibold [&_h3]:mt-4 [&_h3]:font-semibold [&_ol]:ml-5 [&_ol]:list-decimal [&_ul]:ml-5 [&_ul]:list-disc [&_p]:my-2'

const CHANGE = { added: ['done', 'novo'], removed: ['failed', 'removido'], changed: ['warning', 'mudou'] } as const

/** Todas as versões da bíblia: quem fez, por quê, quando foi aprovada; ver, comparar e restaurar. */
export function VersionsTab({ series }: { series: SeriesDetail }) {
  const ref = series.short_id
  const versions = useBibleVersions(ref)
  const restore = useRestoreBible(ref)
  const [viewing, setViewing] = useState<number | null>(null)
  const [comparing, setComparing] = useState<number | null>(null)

  if (versions.isLoading) return <Loading />
  if (!versions.data?.length) return <Empty>Nenhuma versão ainda.</Empty>

  return (
    <>
      <Card className="divide-y divide-zinc-100">
        {versions.data.map((v) => (
          <div key={v.version} className="flex flex-wrap items-center gap-3 p-3 text-sm">
            <span className="w-10 font-semibold">v{v.version}</span>
            <Badge tone={v.author === 'user' ? 'outline' : 'neutral'}>{v.author === 'user' ? 'você' : 'agente'}</Badge>
            {v.is_current ? <Badge tone="running">atual</Badge> : null}
            {v.approved_at ? <Badge tone="done">aprovada {formatDateTime(v.approved_at)}</Badge> : null}
            <span className="min-w-0 flex-1 truncate text-zinc-600" title={v.note}>{v.note || (v.version === 1 ? 'Primeira versão' : '—')}</span>
            <span className="text-xs text-zinc-500">{formatDateTime(v.created_at)}</span>
            <Button size="sm" variant="ghost" onClick={() => setViewing(v.version)}><History /> Ver</Button>
            {!v.is_current ? (
              <>
                <Button size="sm" variant="ghost" onClick={() => setComparing(v.version)}><GitCompare /> Comparar com a atual</Button>
                <Button size="sm" variant="outline" disabled={restore.isPending || series.bible_status === 'writing'} onClick={() => {
                  if (window.confirm(`Restaurar a v${v.version}? Ela volta como uma versão nova (esperando aprovação); nada se perde do histórico.`)) restore.mutate(v.version)
                }}><RotateCcw /> Restaurar</Button>
              </>
            ) : null}
          </div>
        ))}
      </Card>
      <ViewDialog seriesRef={ref} version={viewing} onClose={() => setViewing(null)} />
      <DiffDialog seriesRef={ref} from={comparing} current={series.bible_version} onClose={() => setComparing(null)} />
    </>
  )
}

function ViewDialog({ seriesRef, version, onClose }: { seriesRef: string; version: number | null; onClose: () => void }) {
  const { data, isLoading } = useBibleVersion(seriesRef, version)
  return (
    <Dialog open={version !== null} onOpenChange={(v) => !v && onClose()}>
      <DialogContent title={`Bíblia v${version}`} description={data?.note || undefined} className="max-w-3xl">
        {isLoading || !data ? <Loading /> : <div className={MARKDOWN}><Markdown>{data.markdown}</Markdown></div>}
      </DialogContent>
    </Dialog>
  )
}

/** Lista de mudanças campo a campo (antes riscado, depois em verde). */
export function DiffList({ diff }: { diff: DiffEntry[] }) {
  if (!diff.length) return <Empty>Nenhuma mudança.</Empty>
  return (
    <div className="divide-y divide-zinc-100">
      {diff.map((d) => (
        <div key={d.path} className="py-3 text-sm">
          <div className="mb-1 flex items-center gap-2">
            <span className="font-medium">{d.label}</span>
            <Badge tone={CHANGE[d.change][0]}>{CHANGE[d.change][1]}</Badge>
          </div>
          <div className="grid gap-2 md:grid-cols-2">
            <p className="rounded bg-red-50 p-2 text-red-900 line-through decoration-red-300">{showValue(d.before)}</p>
            <p className="rounded bg-emerald-50 p-2 text-emerald-900">{showValue(d.after)}</p>
          </div>
        </div>
      ))}
    </div>
  )
}

function DiffDialog({ seriesRef, from, current, onClose }: { seriesRef: string; from: number | null; current: number; onClose: () => void }) {
  const { data, isLoading } = useBibleDiff(seriesRef, from)
  return (
    <Dialog open={from !== null} onOpenChange={(v) => !v && onClose()}>
      <DialogContent title={`O que mudou da v${from} para a v${current}`} className="max-w-3xl">
        {isLoading || !data ? <Loading /> : data.length === 0 ? <Empty>As duas versões são iguais.</Empty> : <DiffList diff={data} />}
      </DialogContent>
    </Dialog>
  )
}

/** Valor de um campo da bíblia em texto (para a comparação entre versões). */
function showValue(value: unknown): ReactNode {
  if (value === null || value === undefined || value === '') return <Missing>vazio</Missing>
  if (Array.isArray(value)) return value.map((v, i) => <Fragment key={i}>{i ? '; ' : ''}{String(v)}</Fragment>)
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}
