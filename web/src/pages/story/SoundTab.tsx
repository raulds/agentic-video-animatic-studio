import { RotateCcw } from 'lucide-react'
import { useArtifact, useRedo, useSounds } from '../../api/hooks'
import { Empty, Loading } from '../../components/States'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../../components/ui/card'
import { canRedoAsset, type Detail } from './common'

const AT: Record<string, string> = { start: 'no começo', middle: 'no meio', end: 'no fim' }

export function SoundTab({ story }: { story: Detail }) {
  const ref = story.short_id
  const design = useArtifact(ref, 'sound_design')
  const redo = useRedo(ref)
  const ids = design.data ? [...design.data.data.cues.map((c) => c.sound_id), ...(design.data.data.music_id ? [design.data.data.music_id] : [])] : []
  const sounds = useSounds(ids)
  if (design.isLoading) return <Loading />
  if (!design.data) return <Empty>A sonoplastia acontece na produção.</Empty>
  const d = design.data.data
  const byId = Object.fromEntries((sounds.data ?? []).map((s) => [s.id, s]))
  const music = d.music_id ? byId[d.music_id] : undefined

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        {canRedoAsset(story.stage) ? (
          <Button variant="outline" disabled={redo.isPending} onClick={() => redo.mutate('sound')}><RotateCcw /> Refazer sonoplastia</Button>
        ) : null}
      </div>
      <Card>
        <CardHeader><CardTitle>Trilha</CardTitle></CardHeader>
        <CardContent className="text-sm">
          {music ? (
            <div className="space-y-2">
              <p><b>{music.name}</b> · {music.license || 'licença não informada'} {music.author ? `· ${music.author}` : ''} · volume {Math.round(d.music_volume * 100)}%</p>
              {music.needs_credit ? <Badge tone="warning">exige crédito no post</Badge> : null}
              <audio controls preload="none" className="h-8 w-full" src={music.url} />
            </div>
          ) : <p className="text-zinc-500">Nenhuma trilha da biblioteca combinou: o vídeo usa a trilha placeholder.</p>}
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle>Efeitos por shot</CardTitle></CardHeader>
        <CardContent className="space-y-2 text-sm">
          {d.cues.length ? d.cues.map((cue, i) => {
            const snd = byId[cue.sound_id]
            return (
              <div key={i} className="flex flex-wrap items-center gap-3 rounded-md border border-zinc-200 p-2">
                <b className="w-16">Shot {cue.shot_number}</b>
                <span className="min-w-40 flex-1">{cue.request} → {snd?.name ?? `#${cue.sound_id}`}</span>
                <span className="text-xs text-zinc-500">{AT[cue.at]} · volume {Math.round(cue.volume * 100)}%</span>
                {snd ? <audio controls preload="none" className="h-8 w-56" src={snd.url} /> : null}
              </div>
            )
          }) : <p className="text-zinc-500">Nenhum efeito escolhido.</p>}
          {d.notes ? <p className="pt-2 text-xs text-zinc-500">Notas do Sonoplasta: {d.notes}</p> : null}
        </CardContent>
      </Card>
    </div>
  )
}
