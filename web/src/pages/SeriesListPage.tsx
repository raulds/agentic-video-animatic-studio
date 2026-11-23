import { Plus } from 'lucide-react'
import { useState } from 'react'
import { useSeriesList } from '../api/hooks'
import { Empty, ErrorState, Loading, PageTitle } from '../components/States'
import { LinkButton } from '../components/ui/button'
import { SeriesTable } from './DashboardPage'

export function SeriesListPage() {
  const [archived, setArchived] = useState(false)
  const { data, isLoading, error } = useSeriesList(archived)
  return (
    <>
      <PageTitle title="Séries" subtitle="Cada série tem uma bíblia (arco longo, arco curto, plantações e tropos) e vários capítulos."
        actions={<LinkButton to="/nova"><Plus /> Nova história</LinkButton>} />
      <label className="mb-4 flex items-center gap-2 text-sm text-zinc-600">
        <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Mostrar arquivadas
      </label>
      {isLoading ? <Loading /> : error ? <ErrorState error={error} /> : data?.length ? <SeriesTable series={data} /> : <Empty>{archived ? 'Nenhuma série arquivada.' : 'Nenhuma série ainda.'}</Empty>}
    </>
  )
}
