import { Plus } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { useSeriesList, useStories } from '../api/hooks'
import { Empty, ErrorState, Loading, PageTitle } from '../components/States'
import { StatusBadge } from '../components/StatusBadge'
import { LinkButton } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Input, Select } from '../components/ui/form'
import { formatBRL, timeAgo } from '../lib/utils'

const STAGES = [
  ['concept', 'Conceito'], ['script', 'Roteiro'], ['art', 'Arte'], ['storyboard', 'Storyboard'],
  ['production', 'Produção'], ['editing', 'Edição'], ['rendering', 'Render'], ['done', 'Pronto'],
]
const STATUSES = [['running', 'Em andamento'], ['awaiting_approval', 'Esperando você'], ['failed', 'Falhou'], ['done', 'Pronto']]

export function StoriesPage() {
  const [params, setParams] = useSearchParams()
  const filters = {
    status: params.get('status') ?? '', stage: params.get('stage') ?? '', series: params.get('series') ?? '', q: params.get('q') ?? '',
    archived: params.get('arquivadas') === '1',
  }
  const stories = useStories(filters)
  const series = useSeriesList()
  const set = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  return (
    <>
      <PageTitle title="Histórias" subtitle="Capítulos de série e histórias avulsas"
        actions={<LinkButton to="/nova"><Plus /> Nova história</LinkButton>} />
      <div className="mb-4 flex flex-wrap gap-2">
        <Input placeholder="Buscar por título ou ideia" value={filters.q} onChange={(e) => set('q', e.target.value)} className="w-64" />
        <Select value={filters.status} onChange={(e) => set('status', e.target.value)} className="w-44">
          <option value="">Todos os status</option>
          {STATUSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </Select>
        <Select value={filters.stage} onChange={(e) => set('stage', e.target.value)} className="w-40">
          <option value="">Todas as etapas</option>
          {STAGES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </Select>
        <Select value={filters.series} onChange={(e) => set('series', e.target.value)} className="w-56">
          <option value="">Todas as séries</option>
          {series.data?.map((s) => <option key={s.id} value={s.short_id}>{s.title}</option>)}
        </Select>
        <label className="flex items-center gap-2 px-2 text-sm text-zinc-600">
          <input type="checkbox" checked={filters.archived} onChange={(e) => set('arquivadas', e.target.checked ? '1' : '')} /> Mostrar arquivadas
        </label>
      </div>
      {stories.isLoading ? <Loading /> : stories.error ? <ErrorState error={stories.error} /> : !stories.data?.length ? (
        <Empty>{filters.archived ? 'Nenhuma história arquivada com esses filtros.' : 'Nenhuma história com esses filtros.'}</Empty>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b border-zinc-200 text-left text-xs uppercase text-zinc-500">
              <tr><th className="p-3">Título</th><th className="p-3">Série</th><th className="p-3">Etapa</th>
                <th className="p-3">Status</th><th className="p-3">Custo</th><th className="p-3">Atualizada</th><th className="p-3" /></tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {stories.data.map((st) => (
                <tr key={st.id} className="hover:bg-zinc-50">
                  <td className="max-w-xs truncate p-3 font-medium">{st.title}</td>
                  <td className="p-3 text-zinc-600">{st.series ? `${st.series.title} · cap. ${st.series.chapter}` : '—'}</td>
                  <td className="p-3">{st.stage_name}</td>
                  <td className="p-3"><StatusBadge status={st.status} reason={st.status_reason} /></td>
                  <td className="p-3">{formatBRL(st.cost_brl)}</td>
                  <td className="p-3 text-zinc-500">{timeAgo(st.updated_at)}</td>
                  <td className="p-3 text-right"><Link className="text-indigo-700 hover:underline" to={`/historias/${st.short_id}`}>Abrir</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </>
  )
}
