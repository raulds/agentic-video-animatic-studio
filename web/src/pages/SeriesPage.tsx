import { Play } from 'lucide-react'
import { useState } from 'react'
import Markdown from 'react-markdown'
import { Link, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import { useApproveBible, useSeries, useStartChapter } from '../api/hooks'
import { Empty, ErrorState, Loading, PageTitle } from '../components/States'
import { StatusBadge } from '../components/StatusBadge'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { formatBRL } from '../lib/utils'

/** Fase A: leitura da bíblia, aprovar e começar capítulos. Abas, edição e versões chegam na Fase B. */
export function SeriesPage() {
  const { ref = '' } = useParams()
  const navigate = useNavigate()
  const { data, isLoading, error } = useSeries(ref)
  const approve = useApproveBible(ref)
  const start = useStartChapter(ref)
  const [startFirst, setStartFirst] = useState(true)

  if (isLoading) return <Loading />
  if (error || !data) return <ErrorState error={error} />
  const last = data.chapters.filter((c) => c.story).at(-1)
  const nextNumber = (last?.number ?? 0) + 1
  // O visual só é herdado se a arte do capítulo anterior já foi aprovada (o cânone se fixa na aprovação).
  const previousArtApproved = !last?.story || last.story.status === 'done' || !['concept', 'script', 'art'].includes(last.story.stage)

  async function startChapter(number: number) {
    const res = await start.mutateAsync(number)
    toast.success(`Capítulo ${number} começou.`)
    if (res.short_id) navigate(`/historias/${res.short_id}`)
  }

  return (
    <>
      <PageTitle
        title={data.title}
        subtitle={data.logline}
        actions={
          <>
            {data.bible_version ? (
              <Badge tone={data.approved ? 'done' : 'waiting'}>Bíblia v{data.bible_version} · {data.approved ? 'aprovada' : 'esperando aprovação'}</Badge>
            ) : <Badge>Escrevendo a bíblia</Badge>}
            <Badge>{data.chapters_done}/{data.chapters_total} capítulos</Badge>
            <Badge>{formatBRL(data.cost_brl)}</Badge>
          </>
        }
      />
      {data.bible && !data.approved ? (
        <Card className="mb-6 border-indigo-200 bg-indigo-50/50">
          <CardContent className="flex flex-wrap items-center gap-3 pt-4">
            <p className="flex-1 text-sm">Leia a bíblia abaixo. Para pedir ajustes, use por enquanto <code className="rounded bg-white px-1">uv run studio bible revise {data.short_id} "…"</code> (no navegador, na Fase B).</p>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={startFirst} onChange={(e) => setStartFirst(e.target.checked)} /> e começar o capítulo 1
            </label>
            <Button disabled={approve.isPending} onClick={async () => {
              const res = await approve.mutateAsync(startFirst)
              if (res.short_id) navigate(`/historias/${res.short_id}`)
            }}>Aprovar bíblia</Button>
          </CardContent>
        </Card>
      ) : null}
      <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
        <Card>
          <CardContent className="prose-sm max-w-none pt-4 [&_h1]:text-lg [&_h1]:font-semibold [&_h2]:mt-6 [&_h2]:text-base [&_h2]:font-semibold [&_h3]:mt-4 [&_h3]:font-semibold [&_ol]:ml-5 [&_ol]:list-decimal [&_ul]:ml-5 [&_ul]:list-disc [&_p]:my-2">
            {data.bible_markdown ? <Markdown>{data.bible_markdown}</Markdown> : <Empty>A bíblia ainda está sendo escrita.</Empty>}
          </CardContent>
        </Card>
        <div className="space-y-3">
          <Card>
            <CardHeader><CardTitle>Capítulos</CardTitle></CardHeader>
            <CardContent className="space-y-2">
              {data.chapters.map((c) => (
                <div key={c.number} className="flex items-center gap-2 rounded-md border border-zinc-200 p-2 text-sm">
                  <span className="w-6 text-zinc-500">{c.number}</span>
                  <span className="min-w-0 flex-1 truncate" title={c.summary}>{c.title}</span>
                  {c.story ? (
                    <>
                      <StatusBadge status={c.story.status} reason={c.story.status_reason} />
                      <Link className="text-indigo-700 hover:underline" to={`/historias/${c.story.short_id}`}>Abrir</Link>
                    </>
                  ) : c.number === nextNumber && data.approved && previousArtApproved ? (
                    <Button size="sm" disabled={start.isPending} onClick={() => startChapter(c.number)}><Play /> Começar</Button>
                  ) : c.number === nextNumber && data.approved ? (
                    <Button size="sm" variant="ghost" disabled={start.isPending}
                      title={`A arte do capítulo ${last?.number} ainda não foi aprovada: o visual dos personagens não será herdado.`}
                      onClick={() => window.confirm(`A arte do capítulo ${last?.number} ainda não foi aprovada, então o visual dos personagens não será herdado. Começar mesmo assim?`) && startChapter(c.number)}>
                      Começar mesmo assim
                    </Button>
                  ) : <span className="text-xs text-zinc-400">não iniciado</span>}
                </div>
              ))}
            </CardContent>
          </Card>
          <p className="text-xs text-zinc-500">Comece o próximo capítulo depois de aprovar a arte do anterior, para o visual dos personagens ser herdado.</p>
        </div>
      </div>
    </>
  )
}
