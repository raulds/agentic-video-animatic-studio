import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { useClients, useCreateStory } from '../api/hooks'
import { Button } from './ui/button'
import { Dialog, DialogContent } from './ui/dialog'
import { Field, Input, Select, Textarea } from './ui/form'

/** Modo rápido: história avulsa direto da ideia, sem entrevista (a entrevista entra na Fase B). */
export function QuickStoryDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const navigate = useNavigate()
  const clients = useClients()
  const create = useCreateStory()
  const [form, setForm] = useState({
    idea: '', duration: 40, format: '9:16' as '9:16' | '16:9',
    platform: 'instagram' as 'instagram' | 'youtube_shorts' | 'youtube', images: 'gemini' as 'gemini' | 'placeholder',
    review: true, budget_brl: 8, notes: '', client: 'revisio',
  })
  const set = <K extends keyof typeof form>(key: K, value: (typeof form)[K]) => setForm((f) => ({ ...f, [key]: value }))

  async function submit(e: FormEvent) {
    e.preventDefault()
    const story = await create.mutateAsync(form)
    toast.success('História criada. O conceito já está sendo escrito.')
    onOpenChange(false)
    navigate(`/historias/${story.short_id}`)
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        title="Nova história rápida"
        description="Uma história avulsa direto da ideia, sem entrevista nem bíblia. Séries e a entrevista chegam na Fase B (por enquanto, pela CLI: uv run studio new)."
      >
        <form onSubmit={submit} className="space-y-4">
          <Field label="Ideia">
            <Textarea required minLength={3} value={form.idea} onChange={(e) => set('idea', e.target.value)}
              placeholder="Ex.: um residente que vive no plantão exatamente a doença que estudou na véspera" />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Duração (s)">
              <Input type="number" min={10} max={600} value={form.duration} onChange={(e) => set('duration', Number(e.target.value))} />
            </Field>
            <Field label="Orçamento (R$)">
              <Input type="number" min={1} step={0.5} value={form.budget_brl} onChange={(e) => set('budget_brl', Number(e.target.value))} />
            </Field>
            <Field label="Vídeo">
              <Select value={form.format} onChange={(e) => set('format', e.target.value as typeof form.format)}>
                <option value="9:16">9:16 (Reels, Shorts, TikTok)</option>
                <option value="16:9">16:9 (YouTube)</option>
              </Select>
            </Field>
            <Field label="Plataforma">
              <Select value={form.platform} onChange={(e) => set('platform', e.target.value as typeof form.platform)}>
                <option value="instagram">Instagram</option>
                <option value="youtube_shorts">YouTube Shorts</option>
                <option value="youtube">YouTube</option>
              </Select>
            </Field>
            <Field label="Imagens">
              <Select value={form.images} onChange={(e) => set('images', e.target.value as typeof form.images)}>
                <option value="gemini">Gemini (pago)</option>
                <option value="placeholder">Placeholder (sem custo)</option>
              </Select>
            </Field>
            <Field label="Cliente">
              <Select value={form.client} onChange={(e) => set('client', e.target.value)}>
                {(clients.data ?? [{ slug: 'revisio', name: 'Revisio' }]).map((c) => (
                  <option key={c.slug} value={c.slug}>{c.name}</option>
                ))}
              </Select>
            </Field>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={form.review} onChange={(e) => set('review', e.target.checked)} />
            Revisor ligado (confere cada imagem; mais caro e mais seguro)
          </label>
          <Field label="Observações (opcional)">
            <Input value={form.notes} onChange={(e) => set('notes', e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => onOpenChange(false)}>Cancelar</Button>
            <Button type="submit" disabled={create.isPending}>{create.isPending ? 'Criando…' : 'Criar e começar'}</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
