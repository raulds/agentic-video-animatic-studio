import { Plus } from 'lucide-react'
import { useSeriesList } from '../api/hooks'
import { Empty, ErrorState, Loading, PageTitle } from '../components/States'
import { LinkButton } from '../components/ui/button'
import { SeriesTable } from './DashboardPage'

export function SeriesListPage() {
  const { data, isLoading, error } = useSeriesList()
  return (
    <>
      <PageTitle title="Séries" subtitle="Cada série tem uma bíblia (arco longo, arco curto, plantações e tropos) e vários capítulos."
        actions={<LinkButton to="/nova"><Plus /> Nova história</LinkButton>} />
      {isLoading ? <Loading /> : error ? <ErrorState error={error} /> : data?.length ? <SeriesTable series={data} /> : <Empty>Nenhuma série ainda.</Empty>}
    </>
  )
}
