import { Copy, Download, RotateCcw } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { useArtifact, useRedo } from '../../api/hooks'
import { Empty } from '../../components/States'
import { Button } from '../../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../../components/ui/card'
import { Select } from '../../components/ui/form'
import { cn, seconds } from '../../lib/utils'
import { aspectClass, canRedoAsset, type Detail } from './common'

export function VideoTab({ story }: { story: Detail }) {
  const ref = story.short_id
  const redo = useRedo(ref)
  const board = useArtifact(ref, 'storyboard')
  const script = useArtifact(ref, 'script')
  const [shot, setShot] = useState('')
  const [line, setLine] = useState('')
  const video = story.video
  if (!video) return <Empty>O vídeo aparece aqui depois do render.</Empty>
  const allowed = canRedoAsset(story.stage)

  async function copyCredits() {
    const text = await (await fetch(video!.credits_url!)).text()
    await navigator.clipboard.writeText(text)
    toast.success('Créditos copiados')
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,26rem)_1fr]">
      <div>
        <video key={video.url} controls className={cn('w-full rounded-lg bg-black', aspectClass(story.briefing.format))} src={video.url} />
        <p className="mt-2 text-sm text-zinc-500">Versão {video.version} · {seconds(video.duration_s)}</p>
      </div>
      <div className="space-y-4">
        <Card>
          <CardHeader><CardTitle>Refazer uma parte</CardTitle></CardHeader>
          <CardContent className="space-y-3 text-sm">
            <p className="text-zinc-600">Cada pedido refaz só aquela parte e, depois, a edição e o render.</p>
            <div className="flex flex-wrap items-center gap-2">
              <Select value={shot} onChange={(e) => setShot(e.target.value)} className="w-40">
                <option value="">Escolha o shot</option>
                {board.data?.data.shots.map((s) => <option key={s.number} value={s.number}>Shot {s.number}</option>)}
              </Select>
              <Button variant="outline" disabled={!allowed || !shot || redo.isPending} onClick={() => redo.mutate(`shot:${shot}`)}><RotateCcw /> Refazer shot</Button>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Select value={line} onChange={(e) => setLine(e.target.value)} className="w-72">
                <option value="">Escolha a fala</option>
                {script.data?.data.scenes.flatMap((s) => s.lines).map((l) => (
                  <option key={l.id} value={l.id}>{l.id} · {l.speaker}: {l.text.slice(0, 40)}</option>
                ))}
              </Select>
              <Button variant="outline" disabled={!allowed || !line || redo.isPending} onClick={() => redo.mutate(`line:${line}`)}><RotateCcw /> Refazer fala</Button>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" disabled={!allowed || redo.isPending} onClick={() => redo.mutate('sound')}><RotateCcw /> Refazer sonoplastia</Button>
              <Button variant="outline" disabled={!allowed || redo.isPending} onClick={() => redo.mutate('timeline')}><RotateCcw /> Refazer edição</Button>
            </div>
          </CardContent>
        </Card>
        <div className="flex flex-wrap gap-2">
          <a href={video.url} download className="inline-flex h-9 items-center gap-2 rounded-md border border-zinc-300 bg-white px-4 text-sm font-medium hover:bg-zinc-50"><Download className="size-4" /> Baixar MP4</a>
          {video.credits_url ? <Button variant="outline" onClick={copyCredits}><Copy /> Copiar créditos</Button> : null}
        </div>
      </div>
    </div>
  )
}
