import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

export const api = createClient<paths>({ baseUrl: '' })

export type Schemas = components['schemas']
export type StorySummary = Schemas['StorySummary']
export type StoryDetail = Schemas['StoryDetail']
export type Dashboard = Schemas['Dashboard']
export type Health = Schemas['Health']
export type SeriesSummary = Schemas['SeriesSummary']
export type SeriesDetail = Schemas['SeriesDetail']
export type AssetOut = Schemas['AssetOut']
export type Script = Schemas['Script']
export type StoryConcept = Schemas['StoryConcept']
export type StyleBible = Schemas['StyleBible']
export type Storyboard = Schemas['Storyboard']
export type Casting = Schemas['Casting']
export type SoundDesign = Schemas['SoundDesign']
export type SoundOut = Schemas['SoundOut']
export type InterviewDetail = Schemas['InterviewDetail']
export type SeriesBible = Schemas['SeriesBible']
export type DiffEntry = Schemas['DiffEntry']
export type EpisodeMode = SeriesDetail['episode_mode']

/** Formato dos capítulos de uma série. */
export const EPISODE_MODES: Record<EpisodeMode, string> = {
  caso: 'Caso fechado em cada capítulo',
  pergunta: 'Pergunta no final (A, B ou C)',
}

/** Erro de uma chamada à API, com a mensagem que o servidor mandou (em português). */
export class ApiError extends Error {
  status: number
  /** Lista de problemas quando a bíblia editada quebra as regras (422). */
  problems: string[]
  constructor(status: number, message: string, problems: string[] = []) {
    super(message)
    this.status = status
    this.problems = problems
  }
}

type Result<T> = { data?: T; error?: unknown; response: Response }

export function detailOf(error: unknown): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail.map((d) => (d as { msg?: string }).msg ?? JSON.stringify(d)).join('; ')
  }
  return 'Erro inesperado no servidor'
}

/** Devolve os dados ou lança ApiError com a mensagem do servidor. */
export async function unwrap<T>(promise: Promise<Result<T>>): Promise<T> {
  const { data, error, response } = await promise
  if (error !== undefined || data === undefined) {
    const problems = (error as { problems?: string[] } | undefined)?.problems ?? []
    throw new ApiError(response.status, detailOf(error), problems)
  }
  return data
}
