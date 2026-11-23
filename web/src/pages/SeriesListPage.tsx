import { useSeriesList } from '../api/hooks'
import { Empty, ErrorState, Loading, PageTitle } from '../components/States'
import { SeriesTable } from './DashboardPage'

export function SeriesListPage() {
  const { data, isLoading, error } = useSeriesList()
  return (
    <>
      <PageTitle title="Séries" subtitle="Cada série tem uma bíblia e vários capítulos. Criar séries pelo navegador chega na Fase B (por enquanto: uv run studio new)." />
      {isLoading ? <Loading /> : error ? <ErrorState error={error} /> : data?.length ? <SeriesTable series={data} /> : <Empty>Nenhuma série ainda.</Empty>}
    </>
  )
}
