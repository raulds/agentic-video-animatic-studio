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
  bibleVersions: (ref: string) => ['series', ref, 'versions'] as const,
  bibleVersion: (ref: string, version: number) => ['series', ref, 'versions', version] as const,
  bibleDiff: (ref: string, from: number, to?: number) => ['series', ref, 'diff', from, to ?? 'atual'] as const,
  interviews: (status?: string) => ['interviews', status ?? 'all'] as const,
  interview: (ref: string) => ['interview', ref] as const,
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
    mutationFn: ({ number, force = false }: { number: number; force?: boolean }) =>
      unwrap(api.POST('/api/series/{ref}/chapters', { params: { path: { ref } }, body: { number, force } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['series'] })
      qc.invalidateQueries({ queryKey: keys.dashboard })
    },
    onError: (error) => toast.error(error.message),
  })
}

// ------------------------------------------------------------------ bíblia

export function useBibleVersions(ref: string, enabled = true) {
  return useQuery({
    queryKey: keys.bibleVersions(ref),
    enabled,
    queryFn: () => unwrap(api.GET('/api/series/{ref}/bible/versions', { params: { path: { ref } } })),
  })
}

export function useBibleVersion(ref: string, version: number | null) {
  return useQuery({
    queryKey: keys.bibleVersion(ref, version ?? 0),
    enabled: version !== null,
    queryFn: () =>
      unwrap(api.GET('/api/series/{ref}/bible/versions/{version}', { params: { path: { ref, version: version! } } })),
  })
}

export function useBibleDiff(ref: string, from: number | null, to?: number) {
  return useQuery({
    queryKey: keys.bibleDiff(ref, from ?? 0, to),
    enabled: from !== null,
    queryFn: () =>
      unwrap(api.GET('/api/series/{ref}/bible/diff', { params: { path: { ref }, query: { from: from!, to: to ?? null } } })),
  })
}

/** Ações da bíblia que devolvem a série atualizada. */
function useSeriesAction<V>(ref: string, run: (vars: V) => Promise<Schemas['SeriesDetail']>, success?: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: run,
    onSuccess: (detail) => {
      qc.setQueryData(keys.series(ref), detail)
      qc.invalidateQueries({ queryKey: ['series'] })
      qc.invalidateQueries({ queryKey: keys.dashboard })
      if (success) toast.success(success)
    },
    onError: (error) => {
      if (!(error instanceof ApiError && error.problems.length)) toast.error(error.message)
    },
  })
}

export function useReviseBible(ref: string) {
  return useSeriesAction(
    ref,
    (feedback: string) =>
      unwrap(api.POST('/api/series/{ref}/bible/revise', { params: { path: { ref } }, body: { feedback } })),
    'Ajuste pedido. O Roteirista da Série está escrevendo uma versão nova.',
  )
}

export function useRetryBible(ref: string) {
  return useSeriesAction(
    ref,
    () => unwrap(api.POST('/api/series/{ref}/bible/retry', { params: { path: { ref } } })),
    'Tentando de novo.',
  )
}

export function useSaveBible(ref: string) {
  return useSeriesAction(
    ref,
    ({ bible, note }: { bible: Schemas['SeriesBible']; note: string }) =>
      unwrap(api.PUT('/api/series/{ref}/bible', { params: { path: { ref } }, body: { bible, note } })),
    'Versão nova salva. Ela espera a sua aprovação.',
  )
}

export function useRestoreBible(ref: string) {
  return useSeriesAction(
    ref,
    (version: number) =>
      unwrap(api.POST('/api/series/{ref}/bible/restore', { params: { path: { ref } }, body: { version } })),
    'Versão restaurada como versão nova.',
  )
}

export function validateBible(ref: string, bible: Schemas['SeriesBible']) {
  return unwrap(api.POST('/api/series/{ref}/bible/validate', { params: { path: { ref } }, body: { bible } }))
}

export function useCreateSeries() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['CreateSeries']) => unwrap(api.POST('/api/series', { body })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['series'] })
      qc.invalidateQueries({ queryKey: keys.dashboard })
    },
    onError: (error) => toast.error(error.message),
  })
}

// ------------------------------------------------------------------ entrevista

export function useInterview(ref: string) {
  return useQuery({
    queryKey: keys.interview(ref),
    queryFn: () => unwrap(api.GET('/api/interviews/{ref}', { params: { path: { ref } } })),
  })
}

export function useInterviews(status?: 'open' | 'done') {
  return useQuery({
    queryKey: keys.interviews(status),
    queryFn: () => unwrap(api.GET('/api/interviews', { params: { query: { status: status ?? null } } })),
  })
}

export function useCreateInterview() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['CreateInterview']) => unwrap(api.POST('/api/interviews', { body })),
    onSuccess: (detail) => {
      qc.setQueryData(keys.interview(detail.short_id), detail)
      qc.invalidateQueries({ queryKey: keys.dashboard })
    },
    onError: (error) => toast.error(error.message),
  })
}

/** Uma rodada da conversa: mensagem, opção clicada, "decide você" ou a primeira pergunta. */
export function useInterviewTurn(ref: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (input: { kind: 'message'; text: string } | { kind: 'decide' } | { kind: 'start' }) => {
      const path = { params: { path: { ref } } }
      if (input.kind === 'message') return unwrap(api.POST('/api/interviews/{ref}/messages', { ...path, body: { text: input.text } }))
      if (input.kind === 'decide') return unwrap(api.POST('/api/interviews/{ref}/decide', path))
      return unwrap(api.POST('/api/interviews/{ref}/start', path))
    },
    onSuccess: (turn) => qc.setQueryData(keys.interview(ref), turn.interview),
    onError: (error) => toast.error(error.message),
  })
}

export function useEditSheet(ref: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (fields: Record<string, string | number | null>) =>
      unwrap(api.PATCH('/api/interviews/{ref}/sheet', { params: { path: { ref } }, body: fields })),
    onSuccess: (detail) => qc.setQueryData(keys.interview(ref), detail),
    onError: (error) => toast.error(error.message),
  })
}

export function useReopenInterview(ref: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/interviews/{ref}/reopen', { params: { path: { ref } } })),
    onSuccess: (detail) => {
      qc.setQueryData(keys.interview(ref), detail)
      qc.invalidateQueries({ queryKey: keys.dashboard })
    },
    onError: (error) => toast.error(error.message),
  })
}

export function useFinishInterview(ref: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/interviews/{ref}/finish', { params: { path: { ref } } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.interview(ref) })
      qc.invalidateQueries({ queryKey: ['series'] })
      qc.invalidateQueries({ queryKey: keys.dashboard })
    },
    onError: (error) => toast.error(error.message),
  })
}
