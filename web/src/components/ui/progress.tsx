import { cn } from '../../lib/utils'

export function Progress({ value, className, tone = 'default' }: { value: number; className?: string; tone?: 'default' | 'warning' | 'danger' }) {
  const pct = Math.max(0, Math.min(100, value))
  return (
    <div className={cn('h-1.5 w-full overflow-hidden rounded-full bg-zinc-200', className)}>
      <div
        className={cn('h-full rounded-full transition-all', {
          'bg-indigo-600': tone === 'default',
          'bg-amber-500': tone === 'warning',
          'bg-red-600': tone === 'danger',
        })}
        style={{ width: `${pct}%` }}
      />
    </div>
  )
}
