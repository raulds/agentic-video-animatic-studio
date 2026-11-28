import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { ApiError, api, detailOf, unwrap, type Schemas } from './client'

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

/** A página Workers: atualiza a cada 3 s e também a cada evento (ver useEvents). */
export function useWorkers() {
  return useQuery({
    queryKey: ['workers'],
    queryFn: () => unwrap(api.GET('/api/workers')),
    refetchInterval: 3_000,
    placeholderData: keepPreviousData,
  })
}

/** Reinicia um worker (ou todos, sem id): mata o processo, inclusive um ffmpeg travado, e sobe outro.
 * O que ele estava fazendo volta para a fila na hora e recomeça. */
export function useRestartWorker() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (workerId?: string) =>
      workerId
        ? unwrap(api.POST('/api/workers/{worker_id}/restart', { params: { path: { worker_id: workerId } } }))
        : unwrap(api.POST('/api/workers/restart')),
    onSuccess: (out) => {
      toast.success(out.message)
      qc.invalidateQueries({ queryKey: ['workers'] })
    },
    onError: (error) => toast.error(error.message),
  })
}

export function useHealth() {
  return useQuery({
    queryKey: keys.health,
    queryFn: () => unwrap(api.GET('/api/system/health')),
    refetchInterval: 10_000,
  })
}

export type StoryFilters = { status?: string; stage?: string; series?: string; q?: string; archived?: boolean }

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

export function useSeriesList(archived = false) {
  return useQuery({
    queryKey: [...keys.seriesList, { archived }],
    queryFn: () => unwrap(api.GET('/api/series', { params: { query: { archived } } })),
  })
}

export function useSeries(ref: string) {
  return useQuery({
    queryKey: keys.series(ref),
    queryFn: () => unwrap(api.GET('/api/series/{ref}', { params: { path: { ref } } })),
  })
}

export function useClients() {
  return useQuery({ queryKey: keys.clients, queryFn: () => unwrap(api.GET('/api/clients')) })
}

export function useClient(slug: string | null) {
  return useQuery({
    queryKey: ['clients', slug],
    enabled: !!slug,
    queryFn: () => unwrap(api.GET('/api/clients/{slug}', { params: { path: { slug: slug! } } })),
  })
}

export function useSaveClient() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ slug, profile, create }: { slug: string; profile: Schemas['ClientProfile']; create: boolean }) =>
      create
        ? unwrap(api.POST('/api/clients', { body: { slug, profile } }))
        : unwrap(api.PUT('/api/clients/{slug}', { params: { path: { slug } }, body: profile })),
    onSuccess: (detail) => {
      qc.setQueryData(['clients', detail.slug], detail)
      qc.invalidateQueries({ queryKey: keys.clients })
      toast.success('Perfil salvo. Os agentes usam a versão nova a partir do próximo passo.')
    },
    onError: (error) => toast.error(error.message),
  })
}

export function useSounds(ids: number[]) {
  return useQuery({
    queryKey: keys.sounds(ids),
    enabled: ids.length > 0,
    queryFn: () => unwrap(api.GET('/api/sounds', { params: { query: { ids: ids.join(',') } } })),
  })
}

export function useSoundLibrary(kind: string, q: string) {
  return useQuery({
    queryKey: ['library', kind, q],
    queryFn: () => unwrap(api.GET('/api/sounds', { params: { query: { kind: kind || null, q: q || null } } })),
    placeholderData: keepPreviousData,
  })
}

export type UploadSound = {
  file: File; kind: 'sfx' | 'music'; name: string; description: string; tags: string; license: string; author: string; url: string
}

/** Importa um arquivo: o corpo é o próprio arquivo, os dados vão na URL (sem multipart). */
export function useUploadSound() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ file, ...meta }: UploadSound) => {
      const query = new URLSearchParams({ ...meta, filename: file.name })
      const res = await fetch(`/api/sounds/upload?${query}`, { method: 'POST', body: file })
      if (!res.ok) throw new ApiError(res.status, detailOf(await res.json().catch(() => ({}))))
      return (await res.json()) as Schemas['SoundOut']
    },
    onSuccess: (sound) => {
      qc.invalidateQueries({ queryKey: ['library'] })
      toast.success(`"${sound.name}" entrou na biblioteca (${Math.round(sound.duration_s)} s).`)
    },
    onError: (error) => toast.error(error.message),
  })
}

export function useFreesound() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['FreesoundFetch']) => unwrap(api.POST('/api/sounds/freesound', { body })),
    onSuccess: (sounds) => {
      qc.invalidateQueries({ queryKey: ['library'] })
      toast.success(sounds.length ? `${sounds.length} som(ns) na biblioteca.` : 'Nada encontrado no Freesound.')
    },
    onError: (error) => toast.error(error.message),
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

/** Refaz um asset. Com `instruction`: num shot, o que mudar na imagem; numa fala, como deve soar. */
export function useRedo(ref: string) {
  return useStoryAction(
    ref,
    (input: string | { owner: string; instruction?: string }) => {
      const body = typeof input === 'string' ? { owner: input } : { owner: input.owner, instruction: input.instruction ?? null }
      return unwrap(api.POST('/api/stories/{ref}/redo', { params: { path: { ref } }, body }))
    },
    'Refazendo. A edição e o render vêm em seguida.',
  )
}

/** Edita texto e/ou emoção de uma fala antes de aprovar o roteiro (só ela é gravada de novo). */
export function useEditLine(ref: string) {
  return useStoryAction(
    ref,
    ({ lineId, text, emotion }: { lineId: string; text?: string; emotion?: string }) =>
      unwrap(api.POST('/api/stories/{ref}/lines/{line_id}', {
        params: { path: { ref, line_id: lineId } }, body: { text: text ?? null, emotion: emotion ?? null },
      })),
    'Fala editada. Gravando de novo só ela.',
  )
}

export function useArchiveStory(ref: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (archived: boolean) =>
      unwrap(api.POST('/api/stories/{ref}/archive', { params: { path: { ref } }, body: { archived } })),
    onSuccess: (detail, archived) => {
      qc.setQueryData(keys.story(ref), detail)
      qc.invalidateQueries({ queryKey: ['stories'] })
      qc.invalidateQueries({ queryKey: keys.dashboard })
      toast.success(archived ? 'Arquivada. Ela sai do Painel e da lista.' : 'Desarquivada.')
    },
    onError: (error) => toast.error(error.message),
  })
}

/** Volta um capítulo pronto para o roteiro, com um pedido e, se quiser, uma duração nova. */
export function useReopen(ref: string) {
  return useStoryAction(
    ref,
    (body: Schemas['Reopen']) =>
      unwrap(api.POST('/api/stories/{ref}/reopen', { params: { path: { ref } }, body })),
    'Roteiro reaberto. O Roteirista está fazendo a versão nova.',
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
    mutationFn: ({ number, force = false, question = null }: { number: number; force?: boolean; question?: Schemas['TargetQuestion'] | null }) =>
      unwrap(api.POST('/api/series/{ref}/chapters', { params: { path: { ref } }, body: { number, force, question } })),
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

/** Duração dos capítulos da série. Responde também quais capítulos já criados só mudam reabrindo o roteiro. */
export function useSeriesDuration(ref: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['SeriesDuration']) =>
      unwrap(api.PUT('/api/series/{ref}/duration', { params: { path: { ref } }, body })),
    onSuccess: (out) => {
      qc.setQueryData(keys.series(ref), out.series)
      qc.invalidateQueries({ queryKey: ['series'] })
      qc.invalidateQueries({ queryKey: ['story'] })
    },
    onError: (error) => toast.error(error.message),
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

export function useArchiveSeries(ref: string) {
  return useSeriesAction(
    ref,
    (archived: boolean) => unwrap(api.POST('/api/series/{ref}/archive', { params: { path: { ref } }, body: { archived } })),
  )
}

export function useRequestProposal(ref: string) {
  return useSeriesAction(
    ref,
    () => unwrap(api.POST('/api/series/{ref}/proposal', { params: { path: { ref } } })),
    'Pedido. O Roteirista da Série está lendo os roteiros aprovados.',
  )
}

export function useAcceptProposal(ref: string) {
  return useSeriesAction(
    ref,
    () => unwrap(api.POST('/api/series/{ref}/proposal/accept', { params: { path: { ref } } })),
    'Ajuste aceito: virou uma versão nova da bíblia, já aprovada.',
  )
}

export function useDiscardProposal(ref: string) {
  return useSeriesAction(
    ref,
    () => unwrap(api.POST('/api/series/{ref}/proposal/discard', { params: { path: { ref } } })),
    'Proposta descartada.',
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

type TurnInput = { kind: 'message'; text: string } | { kind: 'decide' } | { kind: 'start' }

/**
 * A rodada em streaming: a mensagem do Estrategista chega enquanto é escrita (`onText`). O servidor
 * manda NDJSON: delta (a mensagem até agora), reset (o modelo recomeçou), done (a rodada salva) ou error.
 */
export function useInterviewStream(ref: string, onText: (text: string) => void) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: TurnInput): Promise<Schemas['TurnOut']> => {
      const res = await fetch(`/api/interviews/${ref}/stream`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ kind: input.kind, text: input.kind === 'message' ? input.text : null }),
      })
      if (!res.ok || !res.body) throw new ApiError(res.status, detailOf(await res.json().catch(() => ({}))))
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
      let buffer = ''
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += value
        let newline = buffer.indexOf('\n')
        while (newline >= 0) {
          const line = buffer.slice(0, newline).trim()
          buffer = buffer.slice(newline + 1)
          newline = buffer.indexOf('\n')
          if (!line) continue
          const event = JSON.parse(line) as
            | { type: 'delta'; text: string } | { type: 'reset' }
            | { type: 'done'; turn: Schemas['TurnOut'] } | { type: 'error'; detail: string }
          if (event.type === 'delta') onText(event.text)
          else if (event.type === 'reset') onText('')
          else if (event.type === 'done') return event.turn
          else throw new ApiError(502, event.detail)
        }
      }
      throw new ApiError(502, 'A conexão com o Estrategista caiu. A conversa ficou salva; tente de novo.')
    },
    onSuccess: (turn) => qc.setQueryData(keys.interview(ref), turn.interview),
    onError: (error) => {
      toast.error(error.message)
      qc.invalidateQueries({ queryKey: keys.interview(ref) })
    },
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
