/**
 * Notificações do sistema (C8): avisam quando algo passa a esperar você, mesmo com a aba em segundo
 * plano. Só aparecem quando a aba não está em foco; com ela à vista, os avisos na tela bastam.
 * A escolha fica no navegador (localStorage), por isso cada navegador ativa a sua.
 */

const KEY = 'studio.notifications'

export type NotificationState = 'unsupported' | 'denied' | 'off' | 'on'

export function notificationState(): NotificationState {
  if (typeof Notification === 'undefined') return 'unsupported'
  if (Notification.permission === 'denied') return 'denied'
  let pref: string | null = null
  try {
    pref = localStorage.getItem(KEY)
  } catch {
    pref = null
  }
  return Notification.permission === 'granted' && pref !== 'off' ? 'on' : 'off'
}

function remember(value: 'on' | 'off') {
  try {
    localStorage.setItem(KEY, value)
  } catch {
    // sem armazenamento (navegação privada): vale só nesta aba
  }
}

export async function enableNotifications(): Promise<NotificationState> {
  if (typeof Notification === 'undefined') return 'unsupported'
  const permission = Notification.permission === 'granted' ? 'granted' : await Notification.requestPermission()
  if (permission === 'granted') remember('on')
  return notificationState()
}

export function disableNotifications(): NotificationState {
  remember('off')
  return notificationState()
}

export function systemNotify(title: string, body: string, onClick: () => void) {
  if (notificationState() !== 'on' || (document.visibilityState === 'visible' && document.hasFocus())) return
  const note = new Notification(title, { body, icon: '/favicon.svg', tag: `${title}:${body}` })
  note.onclick = () => {
    window.focus()
    onClick()
    note.close()
  }
}
