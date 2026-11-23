import { Archive, ArchiveRestore } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router'
import { useArchiveStory, useStory } from '../api/hooks'
import { StageStepper } from '../components/StageStepper'
import { ErrorState, Loading } from '../components/States'
import { StatusBadge } from '../components/StatusBadge'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Progress } from '../components/ui/progress'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs'
import { formatBRL } from '../lib/utils'
import { ActionPanel } from './story/ActionPanel'
import { ActivityTab } from './story/ActivityTab'
import { ArtTab } from './story/ArtTab'
import { Banners } from './story/Banners'
import { ConceptTab } from './story/ConceptTab'
import { ScriptTab } from './story/ScriptTab'
import { ShotsTab } from './story/ShotsTab'
import { SoundTab } from './story/SoundTab'
import { VideoTab } from './story/VideoTab'

const DEFAULT_TAB: Record<string, string> = {
  concept: 'conceito', script: 'roteiro', art: 'arte', storyboard: 'shots', production: 'shots',
  editing: 'video', rendering: 'video', done: 'video',
}

export function StoryPage() {
  const { ref = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const { data: story, isLoading, error } = useStory(ref)
  const archive = useArchiveStory(ref)
  if (isLoading) return <Loading />
  if (error || !story) return <ErrorState error={error} />

  const has = (kind: string) => kind in story.artifacts
  const tabs = [
    { value: 'conceito', label: 'Conceito', enabled: has('concept') },
    { value: 'roteiro', label: 'Roteiro', enabled: has('script') },
    { value: 'arte', label: 'Arte', enabled: has('style_bible') },
    { value: 'shots', label: 'Storyboard e produção', enabled: has('storyboard') },
    { value: 'som', label: 'Som', enabled: has('sound_design') },
    { value: 'video', label: 'Vídeo', enabled: !!story.video },
    { value: 'atividade', label: 'Atividade', enabled: true },
  ]
  const fallback = DEFAULT_TAB[story.stage]
  const wanted = params.get('aba') ?? fallback
  const tab = tabs.find((t) => t.value === wanted && t.enabled)?.value
    ?? [...tabs].reverse().find((t) => t.enabled && t.value !== 'atividade')?.value ?? 'atividade'
  const spent = story.cost.total_brl / story.cost.budget_brl

  return (
    <div className="space-y-4">
      <div>
        <p className="text-sm text-zinc-500">
          {story.series ? (
            <Link className="hover:underline" to={`/series/${story.series.short_id}`}>
              {story.series.title} · Capítulo {story.series.chapter} de {story.series.chapters}
            </Link>
          ) : 'História avulsa'}
          <span className="ml-2 font-mono text-xs text-zinc-400">{story.short_id}</span>
        </p>
        <div className="mt-1 flex flex-wrap items-center gap-3">
          <h1 className="text-xl font-semibold">{story.title}</h1>
          <StatusBadge status={story.status} reason={story.status_reason} />
          {story.archived ? <Badge tone="outline">arquivada</Badge> : null}
          <Button size="sm" variant="ghost" className="ml-auto" disabled={archive.isPending || story.status === 'running'}
            title={story.status === 'running' ? 'Espere a etapa terminar para arquivar' : story.archived ? 'Volta para o Painel e a lista' : 'Some do Painel e da lista (nada é apagado)'}
            onClick={() => archive.mutate(!story.archived)}>
            {story.archived ? <><ArchiveRestore /> Desarquivar</> : <><Archive /> Arquivar</>}
          </Button>
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <StageStepper stages={story.stages} />
        <div className="w-64 text-xs text-zinc-600">
          <p className="mb-1 flex justify-between"><span>Custo</span><span>{formatBRL(story.cost.total_brl)} de {formatBRL(story.cost.budget_brl)}</span></p>
          <Progress value={spent * 100} tone={spent >= 1 ? 'danger' : spent > 0.8 ? 'warning' : 'default'} />
        </div>
      </div>
      <ActionPanel story={story} />
      <Banners story={story} />
      <Tabs value={tab} onValueChange={(v) => setParams((p) => { p.set('aba', v); return p }, { replace: true })}>
        <TabsList>
          {tabs.map((t) => <TabsTrigger key={t.value} value={t.value} disabled={!t.enabled}>{t.label}</TabsTrigger>)}
        </TabsList>
        <TabsContent value="conceito"><ConceptTab ref_={story.short_id} /></TabsContent>
        <TabsContent value="roteiro"><ScriptTab story={story} /></TabsContent>
        <TabsContent value="arte"><ArtTab story={story} /></TabsContent>
        <TabsContent value="shots"><ShotsTab story={story} /></TabsContent>
        <TabsContent value="som"><SoundTab story={story} /></TabsContent>
        <TabsContent value="video"><VideoTab story={story} /></TabsContent>
        <TabsContent value="atividade"><ActivityTab story={story} /></TabsContent>
      </Tabs>
    </div>
  )
}
