import { RotateCcw } from 'lucide-react'
import { useArtifact, useAssets, useRedo } from '../../api/hooks'
import { Empty, Loading } from '../../components/States'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../../components/ui/card'
import { canRedoRef, type Detail } from './common'

export function ArtTab({ story }: { story: Detail }) {
  const ref = story.short_id
  const style = useArtifact(ref, 'style_bible')
  const assets = useAssets(ref)
  const redo = useRedo(ref)
  if (style.isLoading) return <Loading />
  if (!style.data) return <Empty>O Diretor de Arte ainda está trabalhando.</Empty>
  const s = style.data.data
  const inheritedStyle = style.data.feedback === '[herdado da série]'
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex-row items-center justify-between"><CardTitle>Estilo</CardTitle>
          {inheritedStyle ? <Badge tone="outline">herdado da série</Badge> : null}</CardHeader>
        <CardContent className="grid gap-2 text-sm md:grid-cols-2">
          <p><b>Técnica:</b> {s.style}</p>
          <p><b>Paleta:</b> {s.palette}</p>
          <p><b>Luz:</b> {s.lighting}</p>
          {s.avoid.length ? <p><b>Evitar:</b> {s.avoid.join('; ')}</p> : null}
          <p className="md:col-span-2 text-zinc-600"><b className="text-zinc-900">Prompt de estilo:</b> {s.style_prompt}</p>
        </CardContent>
      </Card>
      <div className="grid gap-4 md:grid-cols-2">
        {s.characters.map((c) => {
          const asset = assets.data?.[`ref:${c.name}`]
          return (
            <Card key={c.name} className="overflow-hidden">
              {asset ? (
                <a href={asset.url} target="_blank" rel="noreferrer">
                  <img src={asset.url} alt={`Ficha de ${c.name}`} className="aspect-video w-full bg-zinc-100 object-contain" />
                </a>
              ) : <div className="flex aspect-video items-center justify-center bg-zinc-100 text-sm text-zinc-500">gerando a ficha…</div>}
              <CardContent className="space-y-1 pt-3 text-sm">
                <div className="flex items-center gap-2">
                  <b>{c.name}</b>
                  {asset?.meta.inherited ? <Badge tone="outline">herdada da série</Badge> : null}
                  {asset ? <span className="text-xs text-zinc-500">v{asset.version}</span> : null}
                  {canRedoRef(story.stage) && asset ? (
                    <Button size="sm" variant="outline" className="ml-auto" disabled={redo.isPending}
                      onClick={() => redo.mutate(`ref:${c.name}`)}><RotateCcw /> Refazer ficha</Button>
                  ) : null}
                </div>
                <p className="text-zinc-700">{c.visual_description}</p>
                <p className="text-xs text-zinc-500">Silhueta: {c.silhouette}</p>
              </CardContent>
            </Card>
          )
        })}
      </div>
    </div>
  )
}
