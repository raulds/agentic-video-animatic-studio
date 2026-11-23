import { cva, type VariantProps } from 'class-variance-authority'
import type { HTMLAttributes } from 'react'
import { cn } from '../../lib/utils'

const badgeVariants = cva('inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium', {
  variants: {
    tone: {
      neutral: 'bg-zinc-100 text-zinc-700',
      running: 'bg-sky-50 text-sky-700 ring-1 ring-inset ring-sky-200',
      waiting: 'bg-indigo-600 text-white',
      failed: 'bg-red-50 text-red-700 ring-1 ring-inset ring-red-200',
      warning: 'bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-200',
      done: 'bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-200',
      outline: 'ring-1 ring-inset ring-zinc-300 text-zinc-700',
    },
  },
  defaultVariants: { tone: 'neutral' },
})

export function Badge({ className, tone, ...props }: HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />
}
