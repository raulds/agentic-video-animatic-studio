import { TriangleAlert } from 'lucide-react'
import { useRedo } from '../../api/hooks'
import { Button } from '../../components/ui/button'
import { seconds } from '../../lib/utils'
import { canRedoAsset, type Detail } from './common'

/** Avisos que pedem decisão: Revisor que desistiu de um shot e duração acima do alvo. */
export function Banners({ story }: { story: Detail }) {
  const redo = useRedo(story.short_id)
  const d = story.duration
  return (
    <div className="space-y-3">
      {story.review_warnings.length ? (
        <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm">
          <p className="mb-2 flex items-center gap-2 font-medium text-amber-900">
            <TriangleAlert className="size-4" /> O Revisor desistiu de {story.review_warnings.length} shot(s). A imagem fica no vídeo se você não fizer nada.
          </p>
          <ul className="space-y-2">
            {story.review_warnings.map((w) => (
              <li key={w.shot} className="flex flex-wrap items-center gap-2">
                <span className="font-medium">Shot {w.shot}:</span>
                <span className="flex-1 text-amber-900">{w.issues.join('; ')}</span>
                {canRedoAsset(story.stage) ? (
                  <Button size="sm" variant="outline" disabled={redo.isPending} onClick={() => redo.mutate(`shot:${w.shot}`)}>Refazer imagem</Button>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {d.over && d.auto_revisions >= 2 && story.stage === 'script' ? (
        <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          <p className="flex items-center gap-2 font-medium"><TriangleAlert className="size-4" /> Duração acima do alvo depois de {d.auto_revisions} cortes automáticos</p>
          <p className="mt-1">O vídeo ficaria com ~{seconds(d.estimated_s)} para um alvo de {d.target_s} s. Aprove assim ou peça um ajuste com o que cortar.</p>
        </div>
      ) : null}
      {d.short && d.auto_revisions >= 2 && story.stage === 'script' ? (
        <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          <p className="flex items-center gap-2 font-medium"><TriangleAlert className="size-4" /> Fala curta para a duração exata depois de {d.auto_revisions} tentativas automáticas</p>
          <p className="mt-1">As vozes dão ~{seconds(d.estimated_s)} para um alvo de {d.target_s} s: a edição só completa a diferença com pausas, e ela ficaria longa. Peça um ajuste dizendo o que acrescentar (uma cena, mais falas) ou aprove assim.</p>
        </div>
      ) : null}
    </div>
  )
}
