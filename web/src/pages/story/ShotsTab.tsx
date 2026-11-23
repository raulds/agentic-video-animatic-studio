import { Copy, RotateCcw } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { toast } from 'sonner'
import type { Schemas } from '../../api/client'
import { useArtifact, useAssets, useAssetVersions, useRedo } from '../../api/hooks'
import { Empty, Loading } from '../../components/States'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Dialog, DialogContent } from '../../components/ui/dialog'
import { Textarea } from '../../components/ui/form'
import { cn } from '../../lib/utils'
import { aspectClass, canRedoAsset, reviewOf, type Detail } from './common'

const FRAMING: Record<string, string> = {
  wide: 'plano geral', medium: 'plano médio', close_up: 'close', extreme_close_up: 'close extremo',
  over_shoulder: 'sobre o ombro', pov: 'ponto de vista',
}

function Verdict({ meta, reviewed }: { meta?: Record<string, unknown>; reviewed: boolean }) {
  const review = reviewOf(meta)
  if (!review) return reviewed ? <Badge>aguardando o Revisor</Badge> : <Badge>sem Revisor</Badge>
  if (review.gave_up) return <Badge tone="warning">Revisor desistiu</Badge>
  if (review.approved) return <Badge tone="done">Revisor aprovou</Badge>
  return <Badge tone="failed">reprovada</Badge>
}

export function ShotsTab({ story }: { story: Detail }) {
  const ref = story.short_id
  const board = useArtifact(ref, 'storyboard')
  const script = useArtifact(ref, 'script')
  const assets = useAssets(ref)
  const [open, setOpen] = useState<Schemas['ShotSpec'] | null>(null)
  if (board.isLoading) return <Loading />
  if (!board.data) return <Empty>O storyboard ainda não foi feito.</Empty>
  const reviewed = story.options.images !== 'placeholder' && story.options.review !== false
  const lines = Object.fromEntries((script.data?.data.scenes.flatMap((s) => s.lines) ?? []).map((l) => [l.id, l]))

  return (
    <>
      <p className="mb-3 text-sm text-zinc-600">Trilha: {board.data.data.music_mood}. Clique num shot para ver o prompt, as versões e refazer.</p>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {board.data.data.shots.map((shot) => {
          const asset = assets.data?.[`shot:${shot.number}`]
          return (
            <Card key={shot.number} className="cursor-pointer overflow-hidden hover:ring-2 hover:ring-indigo-300" onClick={() => setOpen(shot)}>
              {asset ? (
                <img src={asset.url} alt={`Shot ${shot.number}`} className={cn('w-full bg-zinc-100 object-cover', aspectClass(story.briefing.format))} loading="lazy" />
              ) : <div className={cn('flex items-center justify-center bg-zinc-100 text-xs text-zinc-500', aspectClass(story.briefing.format))}>gerando…</div>}
              <div className="space-y-1 p-2 text-xs">
                <div className="flex items-center justify-between"><b>Shot {shot.number}</b>{asset ? <span className="text-zinc-500">v{asset.version}</span> : null}</div>
                <p className="text-zinc-500">{FRAMING[shot.framing] ?? shot.framing} · {shot.camera.type}{shot.transition_in !== 'cut' ? ` · ${shot.transition_in}` : ''}</p>
                <div className="flex flex-wrap gap-1">
                  {asset ? <Verdict meta={asset.meta} reviewed={reviewed} /> : null}
                  {(shot.setup_ids ?? []).map((id) => <Badge key={id} tone="outline">{id}</Badge>)}
                </div>
                <p className="line-clamp-2 text-zinc-600">{shot.line_ids.map((id) => lines[id]?.text).filter(Boolean).join(' ')}</p>
              </div>
            </Card>
          )
        })}
      </div>
      {open ? <ShotDialog story={story} shot={open} lines={lines} reviewed={reviewed} onClose={() => setOpen(null)} /> : null}
    </>
  )
}

function ShotDialog({ story, shot, lines, reviewed, onClose }: {
  story: Detail; shot: Schemas['ShotSpec']; lines: Record<string, Schemas['Line']>; reviewed: boolean; onClose: () => void
}) {
  const ref = story.short_id
  const owner = `shot:${shot.number}`
  const versions = useAssetVersions(ref, owner)
  const redo = useRedo(ref)
  const [instruction, setInstruction] = useState('')
  const current = versions.data?.find((v) => v.is_current) ?? versions.data?.[0]
  const review = reviewOf(current?.meta)
  const prompt = (current?.meta.prompt as string | undefined) ?? shot.image_prompt

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent title={`Shot ${shot.number}`} description={`${FRAMING[shot.framing] ?? shot.framing} · câmera ${shot.camera.type} · personagens: ${shot.characters.join(', ') || 'nenhum'}`} className="max-w-4xl">
        <div className="grid gap-4 md:grid-cols-[18rem_1fr]">
          <div>
            {current ? <img src={current.url} alt="" className={cn('w-full rounded-md bg-zinc-100 object-contain', aspectClass(story.briefing.format))} /> : null}
            <div className="mt-3 flex flex-wrap gap-2">
              {canRedoAsset(story.stage) ? (
                <Button size="sm" variant="outline" disabled={redo.isPending} onClick={() => redo.mutate(owner, { onSuccess: onClose })}><RotateCcw /> Refazer imagem</Button>
              ) : <p className="text-xs text-zinc-500">Refazer fica disponível depois do storyboard.</p>}
              <Button size="sm" variant="outline" onClick={() => navigator.clipboard.writeText(prompt).then(() => toast.success('Prompt copiado'))}><Copy /> Copiar prompt</Button>
            </div>
            {canRedoAsset(story.stage) ? (
              <form className="mt-3 space-y-2" onSubmit={(e: FormEvent) => {
                e.preventDefault()
                redo.mutate({ owner, instruction }, { onSuccess: onClose })
              }}>
                <Textarea value={instruction} onChange={(e) => setInstruction(e.target.value)} required minLength={3}
                  aria-label="O que mudar nesta imagem?" placeholder="O que mudar nesta imagem? Ex.: a Ana sorrindo, com a caneta na mão" className="min-h-16" />
                <Button size="sm" type="submit" disabled={redo.isPending}><RotateCcw /> Refazer com instrução</Button>
                {current?.meta.instruction ? <p className="text-xs text-zinc-500">Instrução atual: {String(current.meta.instruction)}</p> : null}
              </form>
            ) : null}
          </div>
          <div className="space-y-3 text-sm">
            <div><p className="font-medium">Descrição pedida</p><p className="whitespace-pre-line text-zinc-700">{(current?.meta.image_prompt as string | undefined) ?? shot.image_prompt}</p></div>
            {shot.line_ids.length ? (
              <div><p className="font-medium">Falas</p>
                {shot.line_ids.map((id) => <p key={id} className="text-zinc-700"><b>{lines[id]?.speaker}:</b> {lines[id]?.text}</p>)}</div>
            ) : null}
            {shot.sfx?.length ? <p><b>Efeitos pedidos:</b> {shot.sfx.join(', ')}</p> : null}
            {review && !review.approved ? (
              <div className="rounded-md bg-amber-50 p-2"><p className="font-medium">Problemas apontados</p><p>{review.issues?.join('; ')}</p>
                {review.fixed_prompt ? <p className="mt-1 text-xs text-zinc-600">Descrição corrigida pelo Revisor: {review.fixed_prompt}</p> : null}</div>
            ) : null}
            <details><summary className="cursor-pointer font-medium">Prompt completo enviado ao gerador</summary>
              <pre className="mt-2 whitespace-pre-wrap rounded bg-zinc-50 p-2 text-xs">{prompt}</pre></details>
            <div>
              <p className="mb-2 font-medium">Versões</p>
              <div className="grid grid-cols-3 gap-2 sm:grid-cols-4">
                {versions.data?.map((v) => (
                  <a key={v.version} href={v.url} target="_blank" rel="noreferrer" className="space-y-1 text-xs">
                    <img src={v.url} alt="" className={cn('w-full rounded bg-zinc-100 object-cover', aspectClass(story.briefing.format), !v.is_current && 'opacity-60')} />
                    <span className="flex flex-wrap items-center gap-1">v{v.version} <Verdict meta={v.meta} reviewed={reviewed} /></span>
                    {v.meta.instruction ? <span className="block text-zinc-500" title={String(v.meta.instruction)}>com instrução</span> : null}
                  </a>
                ))}
              </div>
            </div>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}
