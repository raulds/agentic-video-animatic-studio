import { Pause, Play, RotateCcw } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useArtifact, useArtifactVersions, useAssets, useRedo } from '../../api/hooks'
import { Empty, Loading } from '../../components/States'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../../components/ui/card'
import { cn, formatDateTime, seconds } from '../../lib/utils'
import { canRedoAsset, type Detail } from './common'

const ACTION: Record<string, string> = { planta: 'Plantar', reforça: 'Reforçar', colhe: 'Colher' }

export function ScriptTab({ story }: { story: Detail }) {
  const ref = story.short_id
  const script = useArtifact(ref, 'script')
  const casting = useArtifact(ref, 'casting')
  const versions = useArtifactVersions(ref, 'script')
  const assets = useAssets(ref)
  const redo = useRedo(ref)
  const [playing, setPlaying] = useState<number | null>(null)
  const audio = useRef<HTMLAudioElement | null>(null)

  const lines = script.data?.data.scenes.flatMap((s) => s.lines) ?? []
  const urls = lines.map((l) => assets.data?.[`line:${l.id}`]?.url)

  useEffect(() => () => audio.current?.pause(), [])
  useEffect(() => {
    if (playing === null) return
    const url = urls[playing]
    if (!url) { setPlaying(null); return }
    const el = new Audio(url)
    audio.current?.pause()
    audio.current = el
    el.onended = () => setPlaying((i) => (i !== null && i + 1 < urls.length ? i + 1 : null))
    el.play().catch(() => setPlaying(null))
    return () => el.pause()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing])

  if (script.isLoading) return <Loading />
  if (!script.data) return <Empty>O roteiro ainda está sendo escrito.</Empty>
  const s = script.data.data
  const d = story.duration
  const inherited = casting.data?.feedback === '[herdado da série]'
  let index = -1

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between">
          <div>
            <CardTitle className="text-base">{s.title}</CardTitle>
            <p className="text-sm text-zinc-500">{s.logline}</p>
          </div>
          <Button size="sm" variant="outline" disabled={!urls.some(Boolean)}
            onClick={() => setPlaying((p) => (p === null ? 0 : null))}>
            {playing === null ? <><Play /> Ouvir tudo</> : <><Pause /> Parar</>}
          </Button>
        </CardHeader>
        <CardContent className="space-y-5">
          <p className="text-sm"><span className="font-medium">Gancho:</span> {s.hook}</p>
          {s.scenes.map((scene) => (
            <div key={scene.number}>
              <h4 className="text-sm font-semibold">Cena {scene.number}: {scene.location} ({scene.time_of_day})</h4>
              <p className="mb-2 text-sm italic text-zinc-600">{scene.summary}</p>
              <div className="space-y-2">
                {scene.lines.map((line) => {
                  index += 1
                  const i = index
                  const asset = assets.data?.[`line:${line.id}`]
                  const duration = asset?.meta.duration_s as number | undefined
                  return (
                    <div key={line.id} className={cn('rounded-md border border-zinc-200 p-2 text-sm', playing === i && 'border-indigo-400 bg-indigo-50')}>
                      <div className="flex flex-wrap items-center gap-2">
                        <code className="text-xs text-zinc-400">{line.id}</code>
                        <span className="font-medium">{line.speaker}</span>
                        <span className="text-xs text-zinc-500">({line.emotion})</span>
                        <span className="ml-auto text-xs text-zinc-500">{seconds(duration)}</span>
                        {canRedoAsset(story.stage) ? (
                          <Button size="sm" variant="ghost" title="Gravar esta fala de novo" disabled={redo.isPending}
                            onClick={() => redo.mutate(`line:${line.id}`)}><RotateCcw /></Button>
                        ) : null}
                      </div>
                      <p className="mt-1">{line.text}</p>
                      {asset ? <audio className="mt-2 h-8 w-full" controls preload="none" src={asset.url} /> : (
                        <p className="mt-1 text-xs text-zinc-400">gravando…</p>
                      )}
                    </div>
                  )
                })}
              </div>
            </div>
          ))}
          {s.call_to_action ? <p className="text-sm"><span className="font-medium">CTA:</span> {s.call_to_action}</p> : null}
        </CardContent>
      </Card>

      <div className="space-y-4">
        <Card>
          <CardHeader><CardTitle>Duração</CardTitle></CardHeader>
          <CardContent className="space-y-1 text-sm">
            <p>Alvo: <b>{d.target_s} s</b></p>
            <p>Pelo texto: {seconds(d.script_estimate_s)}</p>
            <p>Falas gravadas: {seconds(d.speech_s)}</p>
            <p className={cn(d.over && 'font-medium text-amber-700')}>Vídeo estimado: {seconds(d.estimated_s)}</p>
            {d.auto_revisions ? <p className="text-xs text-zinc-500">{d.auto_revisions} corte(s) automático(s) por duração</p> : null}
          </CardContent>
        </Card>
        {story.chapter_setups.length ? (
          <Card>
            <CardHeader><CardTitle>Plantações deste capítulo</CardTitle></CardHeader>
            <CardContent className="space-y-2 text-sm">
              {story.chapter_setups.map((st) => (
                <div key={`${st.id}-${st.action}`} className="flex items-start gap-2">
                  <span className={cn('mt-0.5 rounded px-1.5 text-xs', st.done_scene ? 'bg-emerald-100 text-emerald-800' : 'bg-zinc-100 text-zinc-500')}>
                    {st.done_scene ? `cena ${st.done_scene}` : 'falta'}
                  </span>
                  <span><b>{ACTION[st.action]}</b> {st.what} <span className="text-xs text-zinc-500">({st.how})</span></span>
                </div>
              ))}
            </CardContent>
          </Card>
        ) : null}
        {s.setups.length && !story.chapter_setups.length ? (
          <Card>
            <CardHeader><CardTitle>Plantações</CardTitle></CardHeader>
            <CardContent className="space-y-1 text-sm">
              {s.setups.map((u) => <p key={`${u.setup_id}-${u.action}`}><b>{u.action}</b> {u.setup_id} na cena {u.scene}: {u.how}</p>)}
            </CardContent>
          </Card>
        ) : null}
        <Card>
          <CardHeader className="flex-row items-center justify-between"><CardTitle>Vozes</CardTitle>
            {inherited ? <Badge tone="outline">herdadas da série</Badge> : null}</CardHeader>
          <CardContent className="space-y-1 text-sm">
            {casting.data ? casting.data.data.assignments.map((a) => (
              <p key={a.speaker}><b>{a.speaker}</b>: {a.voice} <span className="text-xs text-zinc-500">{a.reason}</span></p>
            )) : <p className="text-zinc-500">Escalando…</p>}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Versões do roteiro</CardTitle></CardHeader>
          <CardContent className="space-y-2 text-sm">
            {versions.data?.map((v) => (
              <div key={v.version} className="border-l-2 border-zinc-200 pl-2">
                <p className="flex items-center gap-2">
                  <b>v{v.version}</b>
                  {v.is_current ? <Badge tone="outline">atual</Badge> : null}
                  {v.approved_at ? <Badge tone="done">aprovada</Badge> : null}
                  {v.feedback.startsWith('[auto]') ? <Badge tone="warning">corte automático</Badge> : null}
                </p>
                <p className="text-xs text-zinc-500">{formatDateTime(v.created_at)}</p>
                {v.feedback && !v.feedback.startsWith('[auto]') ? <p className="text-xs text-zinc-700">Pedido: {v.feedback}</p> : null}
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
