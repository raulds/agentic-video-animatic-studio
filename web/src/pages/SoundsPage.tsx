import { Download, Search, Upload } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useFreesound, useHealth, useSoundLibrary, useUploadSound, type UploadSound } from '../api/hooks'
import { Empty, ErrorState, Loading, PageTitle } from '../components/States'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Dialog, DialogContent } from '../components/ui/dialog'
import { Field, Input, Select, Textarea } from '../components/ui/form'
import { seconds } from '../lib/utils'

/** A biblioteca de sons (efeitos e trilhas) que o Sonoplasta usa em todas as histórias. */
export function SoundsPage() {
  const [kind, setKind] = useState('')
  const [q, setQ] = useState('')
  const [importing, setImporting] = useState(false)
  const [searching, setSearching] = useState(false)
  const { data, isLoading, error } = useSoundLibrary(kind, q)

  return (
    <>
      <PageTitle title="Sons" subtitle="Efeitos e trilhas reaproveitados entre as histórias. Tudo é convertido para FLAC com volume normalizado."
        actions={
          <>
            <Button variant="outline" onClick={() => setSearching(true)}><Search /> Buscar no Freesound</Button>
            <Button onClick={() => setImporting(true)}><Upload /> Importar arquivo</Button>
          </>
        } />
      <div className="mb-4 flex flex-wrap gap-2">
        <Select value={kind} onChange={(e) => setKind(e.target.value)} className="w-44" aria-label="Tipo">
          <option value="">Todos os tipos</option>
          <option value="sfx">Efeitos (sfx)</option>
          <option value="music">Trilhas (music)</option>
        </Select>
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar no nome, descrição e tags" className="w-72" aria-label="Buscar" />
      </div>
      {isLoading ? <Loading /> : error ? <ErrorState error={error} /> : !data?.length ? (
        <Empty>Nenhum som{q || kind ? ' com esses filtros' : ' ainda. Importe um arquivo ou busque no Freesound'}.</Empty>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b border-zinc-200 text-left text-xs uppercase text-zinc-500">
              <tr><th className="p-3">Som</th><th className="p-3">Tipo</th><th className="p-3">Duração</th><th className="p-3">Licença</th><th className="p-3">Ouvir</th></tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {data.map((s) => (
                <tr key={s.id} className="align-top">
                  <td className="max-w-md p-3">
                    <p className="font-medium">{s.name}</p>
                    {s.description ? <p className="line-clamp-2 text-xs text-zinc-500">{s.description}</p> : null}
                    {s.tags.length ? <p className="mt-1 flex flex-wrap gap-1">{s.tags.slice(0, 8).map((t) => <Badge key={t} tone="outline">{t}</Badge>)}</p> : null}
                  </td>
                  <td className="p-3"><Badge>{s.kind === 'music' ? 'trilha' : 'efeito'}</Badge></td>
                  <td className="p-3 whitespace-nowrap">{seconds(s.duration_s)}</td>
                  <td className="p-3 text-xs">
                    <p>{s.license || '—'}{s.needs_credit ? <Badge tone="warning" className="ml-1">pede crédito</Badge> : null}</p>
                    {s.author ? <p className="text-zinc-500">{s.author}</p> : null}
                    {s.source_url ? <a className="text-indigo-700 hover:underline" href={s.source_url} target="_blank" rel="noreferrer">origem</a> : null}
                  </td>
                  <td className="p-3"><audio controls preload="none" src={s.url} className="h-8 w-56" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      <ImportDialog open={importing} onOpenChange={setImporting} />
      <FreesoundDialog open={searching} onOpenChange={setSearching} />
    </>
  )
}

function ImportDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const upload = useUploadSound()
  const [file, setFile] = useState<File | null>(null)
  const [form, setForm] = useState<Omit<UploadSound, 'file'>>({ kind: 'sfx', name: '', description: '', tags: '', license: '', author: '', url: '' })
  const set = <K extends keyof typeof form>(key: K, value: (typeof form)[K]) => setForm((f) => ({ ...f, [key]: value }))

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!file) return
    await upload.mutateAsync({ ...form, file })
    setFile(null)
    setForm((f) => ({ ...f, name: '', description: '', tags: '' }))
    onOpenChange(false)
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Importar arquivo" description="MP3, WAV, OGG, FLAC… Ex.: uma trilha do Pixabay Music (uso comercial sem crédito).">
        <form onSubmit={submit} className="space-y-3">
          <Field label="Arquivo">
            <Input type="file" accept="audio/*" required className="py-1.5" onChange={(e) => {
              const f = e.target.files?.[0] ?? null
              setFile(f)
              if (f && !form.name) set('name', f.name.replace(/\.[^.]+$/, '').replace(/[-_]+/g, ' '))
            }} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Tipo">
              <Select value={form.kind} onChange={(e) => set('kind', e.target.value as 'sfx' | 'music')}>
                <option value="sfx">Efeito (sfx)</option>
                <option value="music">Trilha (music)</option>
              </Select>
            </Field>
            <Field label="Nome"><Input required minLength={2} value={form.name} onChange={(e) => set('name', e.target.value)} /></Field>
          </div>
          <Field label="Descrição" hint="O Sonoplasta escolhe pelos textos: diga o clima e onde cabe.">
            <Textarea value={form.description} onChange={(e) => set('description', e.target.value)} className="min-h-16" />
          </Field>
          <Field label="Tags" hint="Separadas por vírgula."><Input value={form.tags} onChange={(e) => set('tags', e.target.value)} placeholder="porta, madeira, rangido" /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Licença"><Input value={form.license} onChange={(e) => set('license', e.target.value)} placeholder="Pixabay Content License" /></Field>
            <Field label="Autor"><Input value={form.author} onChange={(e) => set('author', e.target.value)} /></Field>
          </div>
          <Field label="URL de origem"><Input type="url" value={form.url} onChange={(e) => set('url', e.target.value)} /></Field>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => onOpenChange(false)}>Cancelar</Button>
            <Button type="submit" disabled={!file || upload.isPending}>{upload.isPending ? 'Importando…' : 'Importar'}</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function FreesoundDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const fetchSounds = useFreesound()
  const health = useHealth()
  const [form, setForm] = useState({ query: '', kind: 'sfx' as 'sfx' | 'music', limit: 3 })
  const enabled = health.data?.freesound.ok ?? true

  async function submit(e: FormEvent) {
    e.preventDefault()
    await fetchSounds.mutateAsync(form)
    onOpenChange(false)
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Buscar no Freesound" description="Só licenças livres (CC0). Os melhores resultados entram na biblioteca já normalizados.">
        <form onSubmit={submit} className="space-y-3">
          {!enabled ? (
            <p className="rounded-md bg-amber-50 p-2 text-sm text-amber-900">Falta a chave: defina FREESOUND_API_KEY no .env (grátis em freesound.org/apiv2/apply).</p>
          ) : null}
          <Field label="Busca (em inglês funciona melhor)">
            <Input required minLength={2} value={form.query} onChange={(e) => setForm({ ...form, query: e.target.value })} placeholder="door creak" />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Tipo">
              <Select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value as 'sfx' | 'music' })}>
                <option value="sfx">Efeito (até 10 s)</option>
                <option value="music">Trilha (30 s a 6 min)</option>
              </Select>
            </Field>
            <Field label="Quantidade">
              <Input type="number" min={1} max={10} value={form.limit} onChange={(e) => setForm({ ...form, limit: Number(e.target.value) })} />
            </Field>
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => onOpenChange(false)}>Cancelar</Button>
            <Button type="submit" disabled={!enabled || fetchSounds.isPending}><Download /> {fetchSounds.isPending ? 'Baixando…' : 'Buscar e importar'}</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
