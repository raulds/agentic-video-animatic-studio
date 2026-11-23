import { Bell, BellOff } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { disableNotifications, enableNotifications, notificationState } from '../lib/notifications'
import { Button } from './ui/button'

/** Liga e desliga os avisos do sistema (quando algo passa a esperar você com a aba em segundo plano). */
export function NotificationsButton() {
  const [state, setState] = useState(notificationState)
  if (state === 'unsupported') return null

  async function toggle() {
    if (state === 'on') {
      setState(disableNotifications())
      toast('Notificações desligadas neste navegador.')
      return
    }
    const next = await enableNotifications()
    setState(next)
    if (next === 'on') toast.success('Notificações ligadas: você é avisado mesmo com a aba em segundo plano.')
    else if (next === 'denied') toast.error('O navegador bloqueou as notificações. Libere nas permissões do site.')
  }

  const title = state === 'on' ? 'Notificações ligadas (clique para desligar)'
    : state === 'denied' ? 'Notificações bloqueadas nas permissões do site' : 'Ativar notificações'
  return (
    <Button variant="ghost" size="icon" onClick={toggle} title={title} aria-label={title} disabled={state === 'denied'}>
      {state === 'on' ? <Bell className="text-indigo-600" /> : <BellOff className="text-zinc-400" />}
    </Button>
  )
}
