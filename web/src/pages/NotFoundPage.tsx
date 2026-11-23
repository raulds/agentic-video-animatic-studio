import { Link } from 'react-router'
import { Empty } from '../components/States'

export function NotFoundPage() {
  return <Empty>Página não encontrada. <Link className="text-indigo-700 underline" to="/">Voltar ao Painel</Link></Empty>
}
