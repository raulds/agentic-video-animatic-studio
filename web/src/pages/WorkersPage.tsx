import { AlertTriangle, Cpu, Inbox, Loader2, Power, Radio, RotateCcw } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import type { Schemas } from '../api/client'
import { useRestartWorker, useWorkers } from '../api/hooks'
import { Empty, ErrorState, Loading, PageTitle, Section } from '../components/States'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent } from '../components/ui/card'
import { Dialog, DialogContent } from '../components/ui/dialog'
import { cn, formatDateTime, timeAgo } from '../lib/utils'

type Job = Schemas['JobOut']

/** Um relógio que anda a cada segundo, para os tempos "há 12 s" contarem ao vivo. */
function useNow(ms = 1000) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), ms)
    return () => window.clearInterval(id)
  }, [ms])
  return now
}

function elapsed(from: string | null | undefined, now: number) {
  if (!from) return '—'
  const s = Math.max(0, Math.round((now - new Date(from).getTime()) / 1000))
  if (s < 60) return `${s} s`
  const m = Math.floor(s / 60)
  return m < 60 ? `${m} min ${s % 60} s` : `${Math.floor(m / 60)} h ${m % 60} min`
}

/** Acima disso, uma tarefa provavelmente travou (segundos, por fila). */
const STUCK_AFTER_S: Record<string, number> = {
  agents: 5 * 60, 'media.image': 3 * 60, 'media.audio': 2 * 60, render: 15 * 60, series: 10 * 60,
}

function seconds(from: string, now: number) {
  return (now - new Date(from).getTime()) / 1000
}

const STATE: Record<Job['state'], [string, 'running' | 'warning' | 'failed' | 'neutral' | 'done']> = {
  executing: ['executando', 'running'],
  retrying: ['esperando nova tentativa', 'warning'],
  orphan: ['sem worker', 'failed'],
  queued: ['na fila', 'neutral'],
  done: ['pronto', 'done'],
  failed: ['falhou', 'failed'],
}

/** Os processos que executam os jobs, o que cada thread está fazendo, as filas e as falhas. */
export function WorkersPage() {
  const { data, isLoading, error } = useWorkers()
  const now = useNow()
  if (isLoading) return <Loading />
  if (error || !data) return <ErrorState error={error} />

  const alive = data.processes.filter((p) => p.alive)
  const threads = alive.reduce((n, p) => n + (p.threads ?? 0), 0)
  const busy = alive.reduce((n, p) => n + p.current.length, 0)
  const waiting = data.queues.reduce((n, q) => n + q.waiting, 0)
  const orphans = data.running.filter((j) => j.state === 'orphan')

  return (
    <>
      <PageTitle title="Workers" subtitle="Quem executa os jobs do orquestrador: agentes, imagens, vozes, edição e render. Atualiza sozinho."
        actions={data.supervisors.length ? <RestartButton label="Reiniciar workers" tasks={busy} /> : null} />

      <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat icon={<Radio />} label="Orquestrador" tone={data.orchestrator.ok ? 'ok' : 'bad'}
          value={data.orchestrator.ok ? 'Ouvindo' : 'Parado'} hint={data.orchestrator.detail} />
        <Stat icon={<Cpu />} label="Processos" tone={alive.length ? 'ok' : 'bad'}
          value={`${alive.length} vivo(s)`} hint={threads ? `${busy} de ${threads} threads ocupadas` : 'sem detalhes das threads'} />
        <Stat icon={<Inbox />} label="Na fila" tone={waiting && !busy ? 'warn' : 'ok'}
          value={`${data.queued.length} job(s)`} hint={`${waiting} mensagem(ns) esperando um worker`} />
        <Stat icon={<AlertTriangle />} label="Falhas (24 h)" tone={data.failed.length ? 'warn' : 'ok'}
          value={String(data.failed.length)} hint={orphans.length ? `${orphans.length} job(s) sem worker` : 'nenhum job perdido'} />
      </div>

      {!alive.length ? (
        <div className="mb-6 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-900">
          Nenhum worker vivo: os jobs ficam na fila até um subir. Rode <code className="rounded bg-white px-1">uv run studio up --web</code>.
        </div>
      ) : null}

      {data.supervisors.map((sup) => (
        <p key={sup.id} className="-mt-3 mb-4 text-xs text-zinc-500">
          Supervisor <code>{sup.host} · pid {sup.pid}</code> ({sup.restarts ? `${sup.restarts} reinício(s); o último ${timeAgo(sup.last_restart_at!)}: ${sup.last_restart_reason}` : 'nenhum reinício'}).
          Se o worker cair, ele sobe de novo sozinho.
        </p>
      ))}

      <Section title="Processos" count={data.processes.length}>
        {data.processes.length ? (
          <div className="grid gap-3 lg:grid-cols-2">
            {data.processes.map((p) => <ProcessCard key={p.id} process={p} now={now} />)}
          </div>
        ) : <Empty>Nenhum processo worker.</Empty>}
      </Section>

      <Section title="Filas">
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b border-zinc-200 text-left text-xs uppercase text-zinc-500">
              <tr>
                <th className="p-3">Fila</th>
                <th className="p-3" title="Mensagens esperando um worker livre">Esperando</th>
                <th className="p-3" title="Pegas por um worker: executando ou na mão dele">Com workers</th>
                <th className="p-3" title="Falharam e esperam o tempo para tentar de novo">Para tentar de novo</th>
                <th className="p-3" title="Esgotaram as tentativas">Mortas</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {data.queues.map((q) => (
                <tr key={q.name}>
                  <td className="p-3"><span className="font-medium">{q.label}</span> <code className="text-xs text-zinc-400">{q.name}</code></td>
                  <td className={cn('p-3', q.waiting && 'font-semibold')}>{q.waiting}</td>
                  <td className="p-3">{q.fetched}</td>
                  <td className={cn('p-3', q.retrying && 'text-amber-700')}>{q.retrying}</td>
                  <td className={cn('p-3', q.dead && 'text-red-700')}>{q.dead}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </Section>

      <Section title="Rodando agora" count={data.running.length + data.series_writing.length}>
        {data.running.length || data.series_writing.length ? (
          <Card className="divide-y divide-zinc-100">
            {data.series_writing.map((se) => (
              <div key={se.short_id} className="flex flex-wrap items-center gap-3 p-3 text-sm">
                <Loader2 className="size-4 animate-spin text-sky-600" />
                <span className="font-medium">{se.kind === 'proposal' ? 'Proposta de ajuste do arco' : 'Bíblia da série'}</span>
                <Link className="text-indigo-700 hover:underline" to={`/series/${se.short_id}`}>{se.title}</Link>
                <Badge tone="running" className="ml-auto">Roteirista da Série</Badge>
              </div>
            ))}
            {data.running.map((j) => <JobRow key={j.id} job={j} now={now} />)}
          </Card>
        ) : <Empty>Nada rodando agora.</Empty>}
      </Section>

      {data.queued.length ? (
        <Section title="Na fila" count={data.queued.length}>
          <Card className="divide-y divide-zinc-100">
            {data.queued.map((j) => <JobRow key={j.id} job={j} now={now} />)}
          </Card>
        </Section>
      ) : null}

      <Section title="Última hora">
        {data.last_hour.length ? (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
            {data.last_hour.map((k) => (
              <Card key={k.kind} className="p-3 text-sm">
                <p className="text-xs text-zinc-500">{k.label}</p>
                <p className="text-lg font-semibold">{k.done}</p>
                <p className="text-xs text-zinc-500">
                  {k.avg_s !== null ? `~${k.avg_s} s cada` : 'concluídos'}
                  {k.failed ? <span className="ml-1 text-red-700">· {k.failed} falha(s)</span> : null}
                </p>
              </Card>
            ))}
          </div>
        ) : <Empty>Nenhum job concluído na última hora.</Empty>}
      </Section>

      <Section title="Falhas recentes" count={data.failed.length}>
        {data.failed.length ? (
          <Card className="divide-y divide-zinc-100">
            {data.failed.map((j) => (
              <div key={j.id} className="space-y-1 p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{j.label}</span>
                  <Link className="text-indigo-700 hover:underline" to={`/historias/${j.story_short_id}`}>{j.story_title || j.story_short_id}</Link>
                  <span className="text-xs text-zinc-500">{j.attempts} tentativa(s) · {j.finished_at ? timeAgo(j.finished_at) : ''}</span>
                  <Link className="ml-auto inline-flex items-center gap-1 text-xs text-indigo-700 hover:underline" to={`/historias/${j.story_short_id}`}>
                    <RotateCcw className="size-3" /> Tentar de novo na história
                  </Link>
                </div>
                <p className="line-clamp-2 font-mono text-xs text-red-800" title={j.error}>{j.error}</p>
              </div>
            ))}
          </Card>
        ) : <Empty>Nenhuma falha nas últimas 24 horas.</Empty>}
      </Section>
      <p className="text-xs text-zinc-400">Atualizado {formatDateTime(data.generated_at)}</p>
    </>
  )
}

function Stat({ icon, label, value, hint, tone }: { icon: ReactNode; label: string; value: string; hint: string; tone: 'ok' | 'warn' | 'bad' }) {
  return (
    <Card className="flex items-start gap-3 p-4">
      <span className={cn('rounded-md p-2 [&_svg]:size-4', tone === 'ok' ? 'bg-emerald-50 text-emerald-700' : tone === 'warn' ? 'bg-amber-50 text-amber-700' : 'bg-red-50 text-red-700')}>
        {icon}
      </span>
      <div className="min-w-0">
        <p className="text-xs text-zinc-500">{label}</p>
        <p className="font-semibold">{value}</p>
        <p className="truncate text-xs text-zinc-500" title={hint}>{hint}</p>
      </div>
    </Card>
  )
}

function ProcessCard({ process: p, now }: { process: Schemas['WorkerProcess']; now: number }) {
  const slots = p.threads ?? 0
  const byThread = new Map(p.current.map((t) => [t.thread, t]))
  return (
    <Card>
      <CardContent className="space-y-3 pt-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className={cn('size-2.5 rounded-full', p.alive ? 'bg-emerald-500' : 'bg-zinc-300')} />
          <span className="font-mono text-sm">{p.host ? `${p.host} · pid ${p.pid}` : p.id}</span>
          {p.alive ? <Badge tone="done">vivo</Badge> : <Badge tone="failed">sem sinal há {elapsed(p.seen_at, now)}</Badge>}
          {p.started_at ? <span className="ml-auto text-xs text-zinc-500">no ar há {elapsed(p.started_at, now)}</span> : null}
          {p.restartable ? <RestartButton workerId={p.id} label="Reiniciar" tasks={p.current.length} small /> : null}
        </div>
        {p.detailed && !p.restartable ? (
          <p className="text-xs text-zinc-500">Sem supervisor (worker de antes desta versão): para poder reiniciar por aqui, pare e suba de novo com <code>uv run studio up --web</code>.</p>
        ) : null}
        {p.detailed ? (
          <>
            <p className="text-xs text-zinc-500">
              {p.processed} processada(s){p.failed ? `, ${p.failed} com erro` : ''} · filas: {p.queues.join(', ')}
            </p>
            <div className="space-y-1">
              {Array.from({ length: slots }, (_, i) => i + 1).map((n) => {
                const t = byThread.get(n)
                const stuck = t ? seconds(t.started_at, now) > (STUCK_AFTER_S[t.queue] ?? 600) : false
                return (
                  <div key={n} className={cn('flex items-center gap-2 rounded-md border px-2 py-1.5 text-sm',
                    stuck ? 'border-amber-300 bg-amber-50' : t ? 'border-sky-200 bg-sky-50/60' : 'border-dashed border-zinc-200 text-zinc-400')}
                    title={stuck ? 'Passou muito do tempo normal desta tarefa: pode ter travado. Reiniciar o worker devolve a tarefa para a fila.' : undefined}>
                    <span className="w-14 shrink-0 text-xs text-zinc-500">thread {n}</span>
                    {t ? (
                      <>
                        <Loader2 className="size-3.5 shrink-0 animate-spin text-sky-600" />
                        <span className="truncate font-medium">{t.label}</span>
                        {t.story_short_id ? (
                          <Link className="truncate text-indigo-700 hover:underline" to={`/historias/${t.story_short_id}`}>{t.story_title || t.story_short_id}</Link>
                        ) : t.series_short_id ? (
                          <Link className="truncate text-indigo-700 hover:underline" to={`/series/${t.series_short_id}`}>{t.story_title || t.series_short_id}</Link>
                        ) : null}
                        {t.retries ? <Badge tone="warning">tentativa {t.retries + 1}</Badge> : null}
                        {stuck ? <Badge tone="warning">parece travada</Badge> : null}
                        <span className="ml-auto shrink-0 text-xs tabular-nums text-zinc-600">{elapsed(t.started_at, now)}</span>
                      </>
                    ) : <span className="text-xs">livre</span>}
                  </div>
                )
              })}
            </div>
          </>
        ) : (
          <p className="text-xs text-zinc-500">Só o sinal de vida: reinicie os workers (<code>uv run studio up --web</code>) para ver as threads.</p>
        )}
      </CardContent>
    </Card>
  )
}

function JobRow({ job: j, now }: { job: Job; now: number }) {
  const [label, tone] = STATE[j.state]
  const since = j.state === 'queued' ? j.created_at : j.started_at ?? j.created_at
  return (
    <div className="flex flex-wrap items-center gap-3 p-3 text-sm">
      <Badge tone={tone}>{label}</Badge>
      <span className="font-medium">{j.label}</span>
      <Link className="truncate text-indigo-700 hover:underline" to={`/historias/${j.story_short_id}`}>{j.story_title || j.story_short_id}</Link>
      {j.attempts > 1 ? <span className="text-xs text-amber-700">tentativa {j.attempts}</span> : null}
      {j.state === 'retrying' && j.error ? <span className="truncate text-xs text-zinc-500" title={j.error}>último erro: {j.error}</span> : null}
      {j.state === 'orphan' ? <span className="text-xs text-red-700" title="Marcado como rodando, mas nenhuma thread está com ele. Se o worker que o pegou morreu, o Dramatiq devolve a mensagem para a fila depois de cerca de 1 minuto sem sinal dele.">nenhuma thread com ele</span> : null}
      <span className="ml-auto shrink-0 text-xs tabular-nums text-zinc-600">
        {j.state === 'queued' ? 'esperando há ' : ''}{elapsed(since, now)}
      </span>
    </div>
  )
}

/** Reiniciar um worker (ou todos): confirma antes, porque interrompe o que está rodando. */
function RestartButton({ workerId, label, tasks, small }: { workerId?: string; label: string; tasks: number; small?: boolean }) {
  const restart = useRestartWorker()
  const [open, setOpen] = useState(false)
  async function confirm() {
    await restart.mutateAsync(workerId)
    setOpen(false)
  }
  return (
    <>
      <Button size={small ? 'sm' : 'default'} variant="outline" disabled={restart.isPending} onClick={() => setOpen(true)}>
        <Power /> {restart.isPending ? 'Reiniciando…' : label}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent title={workerId ? 'Reiniciar este worker?' : 'Reiniciar os workers?'}
          description="O processo é encerrado na hora, junto com o que ele abriu (um ffmpeg travado, por exemplo), e um novo sobe em seguida.">
          <div className="space-y-3 text-sm">
            <p>
              {tasks
                ? `${tasks} tarefa(s) em andamento voltam para a fila agora e recomeçam do zero. O que já foi gasto nelas não volta.`
                : 'Nenhuma tarefa em andamento agora.'}
            </p>
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => setOpen(false)}>Cancelar</Button>
              <Button onClick={confirm} disabled={restart.isPending}><Power /> Reiniciar</Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </>
  )
}
