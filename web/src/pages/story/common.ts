import type { Schemas } from '../../api/client'

export type Detail = Schemas['StoryDetail']

const FROM_PRODUCTION = ['production', 'editing', 'rendering', 'done']

/** Mesmas regras do orquestrador: assets só da produção em diante; fichas também na arte. */
export const canRedoAsset = (stage: string) => FROM_PRODUCTION.includes(stage)
export const canRedoRef = (stage: string) => stage === 'art' || FROM_PRODUCTION.includes(stage)

/** Mesma regra do orquestrador (REOPENABLE): o roteiro reabre depois de aprovado, com a história parada. */
export const canReopen = (story: Schemas['StoryDetail']) =>
  ['art', 'storyboard', 'production', 'editing', 'rendering', 'done'].includes(story.stage) && story.status !== 'running'

export type Review = { approved?: boolean; issues?: string[]; fixed_prompt?: string; gave_up?: boolean }

export const reviewOf = (meta: Record<string, unknown> | undefined) => (meta?.review ?? null) as Review | null

export function aspectClass(format: unknown) {
  return format === '16:9' ? 'aspect-video' : 'aspect-[9/16]'
}
