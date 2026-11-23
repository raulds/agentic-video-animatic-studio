import { AlertTriangle, Download, History, Loader2, MessageSquarePlus, MessagesSquare, Pencil, RotateCw } from 'lucide-react'
import { useState } from 'react'
import Markdown from 'react-markdown'
import { useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import { useApproveBible, useReopenInterview, useRetryBible, useReviseBible, useSeries } from '../api/hooks'
import { FeedbackDialog } from '../components/FeedbackDialog'
import { ErrorState, Loading, PageTitle } from '../components/States'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent } from '../components/ui/card'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs'
import { formatBRL } from '../lib/utils'
import { BibleEditor } from './series/BibleEditor'
import { LongArcTab, OverviewTab, SetupsTab, ShortArcTab, TropesTab } from './series/BibleTabs'
import { ChaptersTab } from './series/ChaptersTab'
import { MARKDOWN, VersionsTab } from './series/VersionsTab'

/** A série: a bíblia em abas (arco longo, arco curto, plantações, tropos), capítulos e versões. */
export function SeriesPage() {
  const { ref = '' } = useParams()
  const navigate = useNavigate()
  const { data, isLoading, error } = useSeries(ref)
  const approve = useApproveBible(ref)
  const revise = useReviseBible(ref)
  const retry = useRetryBible(ref)
  const reopen = useReopenInterview(data?.interview_short_id ?? '')
  const [tab, setTab] = useState('geral')
  const [editing, setEditing] = useState(false)
  const [feedbackOpen, setFeedbackOpen] = useState(false)
  const [startFirst, setStartFirst] = useState(true)

  if (isLoading) return <Loading />
  if (error || !data) return <ErrorState error={error} />
  const bible = data.bible
  const writing = data.bible_status === 'writing'
  const failed = data.bible_status === 'failed'
  const firstStarted = data.locked_chapters.includes(1)

  async function approveBible() {
    const res = await approve.mutateAsync(startFirst && !firstStarted)
    if (res.short_id) {
      toast.success('Capítulo 1 começou.')
      navigate(`/historias/${res.short_id}`)
    }
  }

  async function reopenInterview() {
    await reopen.mutateAsync()
    navigate(`/entrevistas/${data!.interview_short_id}`)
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
            ) : null}
            <Badge>{data.chapters_done}/{data.chapters_total} capítulos prontos</Badge>
            <Badge>{formatBRL(data.cost_brl)}</Badge>
          </>
        }
      />

      {writing ? (
        <Card className="mb-6 border-sky-200 bg-sky-50/60">
          <CardContent className="flex items-center gap-3 pt-4 text-sm text-sky-900">
            <Loader2 className="size-4 animate-spin" />
            {bible ? 'O Roteirista da Série está escrevendo uma versão nova da bíblia.' : 'O Roteirista da Série está escrevendo a bíblia.'} Leva cerca de 1 minuto; esta página atualiza sozinha.
          </CardContent>
        </Card>
      ) : null}
      {failed ? (
        <Card className="mb-6 border-red-200 bg-red-50/60">
          <CardContent className="flex flex-wrap items-center gap-3 pt-4 text-sm text-red-900">
            <AlertTriangle className="size-4" />
            <p className="min-w-0 flex-1">A bíblia não pôde ser escrita: {data.bible_error}</p>
            <Button variant="outline" disabled={retry.isPending} onClick={() => retry.mutate()}><RotateCw /> Tentar de novo</Button>
          </CardContent>
        </Card>
      ) : null}

      {bible && !data.approved && !writing && !editing ? (
        <Card className="mb-6 border-indigo-200 bg-indigo-50/50">
          <CardContent className="flex flex-wrap items-center gap-3 pt-4">
            <p className="min-w-0 flex-1 text-sm">Leia a bíblia nas abas abaixo. Aprove, peça um ajuste ao agente ou edite você mesmo.</p>
            {!firstStarted ? (
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={startFirst} onChange={(e) => setStartFirst(e.target.checked)} /> e começar o capítulo 1
              </label>
            ) : null}
            <Button disabled={approve.isPending} onClick={approveBible}>Aprovar bíblia</Button>
          </CardContent>
        </Card>
      ) : null}

      {bible && !editing ? (
        <div className="mb-4 flex flex-wrap gap-2">
          <Button variant="outline" size="sm" disabled={writing} onClick={() => setFeedbackOpen(true)}><MessageSquarePlus /> Pedir ajuste ao agente</Button>
          <Button variant="outline" size="sm" disabled={writing} onClick={() => setEditing(true)}><Pencil /> Editar</Button>
          {data.interview_short_id ? (
            <Button variant="outline" size="sm" disabled={writing || reopen.isPending} onClick={reopenInterview}><MessagesSquare /> Reabrir entrevista</Button>
          ) : null}
          <a className="inline-flex h-8 items-center gap-2 rounded-md border border-zinc-300 bg-white px-3 text-xs font-medium hover:bg-zinc-50"
            href={`/api/series/${data.short_id}/bible.md`} download><Download className="size-4" /> Baixar .md</a>
          <Button variant="ghost" size="sm" onClick={() => setTab('versoes')}><History /> Versões</Button>
        </div>
      ) : null}

      {editing && bible ? (
        <BibleEditor key={data.bible_version} series={data} onDone={() => setEditing(false)} />
      ) : bible ? (
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList>
            <TabsTrigger value="geral">Visão geral</TabsTrigger>
            <TabsTrigger value="longo">Arco longo</TabsTrigger>
            <TabsTrigger value="curto">Arco curto</TabsTrigger>
            <TabsTrigger value="plantacoes">Plantações ({bible.setups.length})</TabsTrigger>
            <TabsTrigger value="tropos">Tropos ({bible.tropes.length})</TabsTrigger>
            <TabsTrigger value="capitulos">Capítulos ({data.locked_chapters.length}/{bible.chapters.length})</TabsTrigger>
            <TabsTrigger value="versoes">Versões ({data.bible_version})</TabsTrigger>
            <TabsTrigger value="texto">Texto</TabsTrigger>
          </TabsList>
          <TabsContent value="geral"><OverviewTab series={data} bible={bible} /></TabsContent>
          <TabsContent value="longo"><LongArcTab series={data} bible={bible} /></TabsContent>
          <TabsContent value="curto"><ShortArcTab bible={bible} /></TabsContent>
          <TabsContent value="plantacoes"><SetupsTab series={data} bible={bible} /></TabsContent>
          <TabsContent value="tropos"><TropesTab bible={bible} /></TabsContent>
          <TabsContent value="capitulos"><ChaptersTab series={data} bible={bible} /></TabsContent>
          <TabsContent value="versoes"><VersionsTab series={data} /></TabsContent>
          <TabsContent value="texto">
            <Card><CardContent className={`pt-4 ${MARKDOWN}`}><Markdown>{data.bible_markdown}</Markdown></CardContent></Card>
          </TabsContent>
        </Tabs>
      ) : !writing && !failed ? (
        <p className="text-sm text-zinc-500">Esta série ainda não tem bíblia.</p>
      ) : null}

      <FeedbackDialog open={feedbackOpen} onOpenChange={setFeedbackOpen} title="Pedir ajuste na bíblia" pending={revise.isPending}
        description="O Roteirista da Série faz uma versão nova mudando só o que você pedir. Capítulos já produzidos não mudam; a versão atual fica no histórico."
        placeholder="Ex.: a virada do meio está cedo demais; leve para o capítulo 4 e plante a caneta no capítulo 1."
        onSubmit={(text) => revise.mutateAsync(text)} />
    </>
  )
}
