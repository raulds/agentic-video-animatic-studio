import { useState, type FormEvent } from 'react'
import { Button } from './ui/button'
import { Dialog, DialogContent } from './ui/dialog'
import { Textarea } from './ui/form'

/** Caixa "O que mudar?" para pedir uma nova versão do roteiro ou da arte. */
export function FeedbackDialog({
  open, onOpenChange, title, onSubmit, pending,
  description = 'O agente faz uma nova versão mudando só o que você pedir. A versão atual fica no histórico.',
  placeholder = 'O que mudar? Ex.: a cena 2 está longa; corte a fala do narrador e deixe a Ana mais engraçada.',
}: {
  open: boolean; onOpenChange: (v: boolean) => void; title: string; onSubmit: (text: string) => Promise<unknown>
  pending: boolean; description?: string; placeholder?: string
}) {
  const [text, setText] = useState('')
  async function submit(e: FormEvent) {
    e.preventDefault()
    await onSubmit(text)
    setText('')
    onOpenChange(false)
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={title} description={description}>
        <form onSubmit={submit} className="space-y-4">
          <Textarea autoFocus required minLength={3} value={text} onChange={(e) => setText(e.target.value)}
            placeholder={placeholder} />
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => onOpenChange(false)}>Cancelar</Button>
            <Button type="submit" disabled={pending}>{pending ? 'Enviando…' : 'Pedir nova versão'}</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
