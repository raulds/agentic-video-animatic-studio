import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { ApiError, api, unwrap, type Schemas } from './client'

/** Chaves das consultas. Tudo de uma história começa com ['story', ref] (ref = id curto ou inteiro). */
export const keys = {
  dashboard: ['dashboard'] as const,
  health: ['health'] as const,
  stories: (filters: object) => ['stories', filters] as const,
  story: (ref: string) => ['story', ref] as const,
  artifact: (ref: string, kind: string) => ['story', ref, 'artifact', kind] as const,
  artifactVersions: (ref: string, kind: string) => ['story', ref, 'artifact-versions', kind] as const,
  assets: (ref: string) => ['story', ref, 'assets'] as const,
  assetVersions: (ref: string, owner: string) => ['story', ref, 'asset-versions', owner] as const,
  events: (ref: string) => ['story', ref, 'events'] as const,
  runs: (ref: string) => ['story', ref, 'runs'] as const,
  seriesList: ['series'] as const,
  series: (ref: string) => ['series', ref] as const,
  clients: ['clients'] as const,
  sounds: (ids: number[]) => ['sounds', ids] as const,
}

export function useDashboard() {
  return useQuery({ queryKey: keys.dashboard, queryFn: () => unwrap(api.GET('/api/dashboard')) })
}

export function useHealth() {
  return useQuery({
    queryKey: keys.health,
    queryFn: () => unwrap(api.GET('/api/system/health')),
    refetchInterval: 10_000,
  })
}

export type StoryFilters = { status?: string; stage?: string; series?: string; q?: string }

export function useStories(filters: StoryFilters) {
  const query = Object.fromEntries(Object.entries(filters).filter(([, v]) => v)) as StoryFilters
  return useQuery({
    queryKey: keys.stories(query),
    queryFn: () => unwrap(api.GET('/api/stories', { params: { query } })),
    placeholderData: keepPreviousData,
  })
}

export function useStory(ref: string) {
  return useQuery({
    queryKey: keys.story(ref),
    queryFn: () => unwrap(api.GET('/api/stories/{ref}', { params: { path: { ref } } })),
  })
}

type ArtifactKind = 'concept' | 'script' | 'casting' | 'style_bible' | 'storyboard' | 'sound_design' | 'timeline'
type ArtifactData = {
  concept: Schemas['ArtifactOut_StoryConcept_']
  script: Schemas['ArtifactOut_Script_']
  casting: Schemas['ArtifactOut_Casting_']
  style_bible: Schemas['ArtifactOut_StyleBible_']
  storyboard: Schemas['ArtifactOut_Storyboard_']
  sound_design: Schemas['ArtifactOut_SoundDesign_']
  timeline: Schemas['ArtifactOut_Timeline_']
}

export function useArtifact<K extends ArtifactKind>(ref: string, kind: K, enabled = true) {
  return useQuery({
    queryKey: keys.artifact(ref, kind),
    enabled,
    queryFn: async () => {
      const res = await fetch(`/api/stories/${ref}/artifacts/${kind}`)
      if (res.status === 404) return null
      if (!res.ok) throw new ApiError(res.status, 'Falha ao carregar')
      return (await res.json()) as ArtifactData[K]
    },
  })
}

export function useArtifactVersions(ref: string, kind: string, enabled = true) {
  return useQuery({
    queryKey: keys.artifactVersions(ref, kind),
    enabled,
    queryFn: () =>
      unwrap(api.GET('/api/stories/{ref}/artifacts/{kind}/versions', { params: { path: { ref, kind } } })),
  })
}

export function useAssets(ref: string) {
  return useQuery({
    queryKey: keys.assets(ref),
    queryFn: () => unwrap(api.GET('/api/stories/{ref}/assets', { params: { path: { ref } } })),
    select: (assets) => Object.fromEntries(assets.map((a) => [a.owner, a])) as Record<string, Schemas['AssetOut']>,
  })
}

export function useAssetVersions(ref: string, owner: string, enabled = true) {
  return useQuery({
    queryKey: keys.assetVersions(ref, owner),
    enabled,
    queryFn: () =>
      unwrap(api.GET('/api/stories/{ref}/assets/{owner}/versions', { params: { path: { ref, owner } } })),
  })
}

export function useStoryEvents(ref: string) {
  return useQuery({
    queryKey: keys.events(ref),
    queryFn: () => unwrap(api.GET('/api/stories/{ref}/events', { params: { path: { ref }, query: { limit: 300 } } })),
  })
}

export function useRuns(ref: string) {
  return useQuery({
    queryKey: keys.runs(ref),
    queryFn: () => unwrap(api.GET('/api/stories/{ref}/runs', { params: { path: { ref } } })),
  })
}

export function useSeriesList() {
  return useQuery({ queryKey: keys.seriesList, queryFn: () => unwrap(api.GET('/api/series')) })
}

export function useSeries(ref: string) {
  return useQuery({
    queryKey: keys.series(ref),
    queryFn: () => unwrap(api.GET('/api/series/{ref}', { params: { path: { ref } } })),
  })
}

export function useClients() {
  return useQuery({ queryKey: keys.clients, queryFn: () => unwrap(api.GET('/api/clients')), staleTime: Infinity })
}

export function useSounds(ids: number[]) {
  return useQuery({
    queryKey: keys.sounds(ids),
    enabled: ids.length > 0,
    queryFn: () => unwrap(api.GET('/api/sounds', { params: { query: { ids: ids.join(',') } } })),
  })
}

// ------------------------------------------------------------------ ações

function useStoryAction<V>(ref: string, run: (vars: V) => Promise<Schemas['StoryDetail']>, success: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: run,
    onSuccess: (detail) => {
      qc.setQueryData(keys.story(ref), detail)
      qc.invalidateQueries({ queryKey: ['story', ref] })
      qc.invalidateQueries({ queryKey: keys.dashboard })
      toast.success(success)
    },
    onError: (error) => {
      toast.error(error.message)
      qc.invalidateQueries({ queryKey: ['story', ref] })
    },
  })
}

export function useApprove(ref: string) {
  return useStoryAction(
    ref,
    () => unwrap(api.POST('/api/stories/{ref}/approve', { params: { path: { ref } } })),
    'Aprovado. A próxima etapa já começou.',
  )
}

export function useRevise(ref: string) {
  return useStoryAction(
    ref,
    (feedback: string) =>
      unwrap(api.POST('/api/stories/{ref}/revise', { params: { path: { ref } }, body: { feedback } })),
    'Ajuste pedido. Uma nova versão está sendo feita.',
  )
}

export function useRedo(ref: string) {
  return useStoryAction(
    ref,
    (owner: string) => unwrap(api.POST('/api/stories/{ref}/redo', { params: { path: { ref } }, body: { owner } })),
    'Refazendo. A edição e o render vêm em seguida.',
  )
}

export function useRetry(ref: string) {
  return useStoryAction(
    ref,
    (budget_brl?: number) =>
      unwrap(api.POST('/api/stories/{ref}/retry', { params: { path: { ref } }, body: { budget_brl: budget_brl ?? null } })),
    'Retomando a produção.',
  )
}

export function useCreateStory() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['CreateStory']) => unwrap(api.POST('/api/stories', { body })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.dashboard })
      qc.invalidateQueries({ queryKey: ['stories'] })
    },
    onError: (error) => toast.error(error.message),
  })
}

export function useApproveBible(ref: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (start: boolean) =>
      unwrap(api.POST('/api/series/{ref}/bible/approve', { params: { path: { ref } }, body: { start } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['series'] })
      qc.invalidateQueries({ queryKey: keys.dashboard })
      toast.success('Bíblia aprovada.')
    },
    onError: (error) => toast.error(error.message),
  })
}

export function useStartChapter(ref: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (number: number) =>
      unwrap(api.POST('/api/series/{ref}/chapters', { params: { path: { ref } }, body: { number } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['series'] })
      qc.invalidateQueries({ queryKey: keys.dashboard })
    },
    onError: (error) => toast.error(error.message),
  })
}
