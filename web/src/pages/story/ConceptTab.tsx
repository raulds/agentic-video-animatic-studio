import { useArtifact } from '../../api/hooks'
import { Empty, Loading } from '../../components/States'
import { Card, CardContent } from '../../components/ui/card'

export function ConceptTab({ ref_ }: { ref_: string }) {
  const { data, isLoading } = useArtifact(ref_, 'concept')
  if (isLoading) return <Loading />
  if (!data) return <Empty>O conceito ainda não foi escrito.</Empty>
  const c = data.data
  const rows: [string, string][] = [
    ['Premissa', c.premise], ['Verdade do público', c.audience_insight], ['Ângulo', c.angle], ['Tom', c.tone],
    ['Gancho', c.hook], ['Papel da marca', c.brand_role],
  ]
  if (c.setup) rows.push(['Plantação', c.setup])
  if (c.payoff) rows.push(['Colheita', c.payoff])
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
      <Card>
        <CardContent className="space-y-3 pt-4 text-sm">
          <h3 className="text-base font-semibold">{c.working_title}</h3>
          {rows.map(([label, value]) => (
            <p key={label}><span className="font-medium">{label}:</span> {value}</p>
          ))}
          <div>
            <p className="font-medium">Batidas</p>
            <ol className="ml-5 list-decimal">{c.beats.map((b, i) => <li key={i}>{b}</li>)}</ol>
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardContent className="space-y-2 pt-4 text-sm">
          <p className="font-medium">Personagens{c.use_narrator ? ' + Narrador' : ''}</p>
          {c.characters.map((ch) => (
            <p key={ch.name}><span className="font-medium">{ch.name}</span> ({ch.role}): {ch.essence}</p>
          ))}
          <p className="pt-2 text-xs text-zinc-500">O conceito não tem aprovação: ele segue direto para o roteiro.</p>
        </CardContent>
      </Card>
    </div>
  )
}
