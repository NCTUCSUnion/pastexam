import { api, buildWebSocketUrl } from './client'

// Sockets authenticate with a one-time ticket instead of the access token in the
// URL. The preview link the page waits for anyway carries one; it is kept here until
// that socket opens.
const TICKET_LIFETIME_MS = 50 * 1000
const keptTickets = new Map()

// `purpose` is `discussion:<archive_id>`
export function keepWsTicket(purpose, ticket) {
  if (ticket) keptTickets.set(purpose, { ticket, at: Date.now() })
}

function takeWsTicket(purpose) {
  const kept = keptTickets.get(purpose)
  keptTickets.delete(purpose)
  return kept && Date.now() - kept.at < TICKET_LIFETIME_MS ? kept.ticket : null
}

// Opens the socket at `path` with the kept ticket, else with one asked for now
// (reconnects). Resolves to null when no socket
// can be opened. The server closes a socket with 4401 when its access token expires;
// asking for the next ticket then renews the token, or logs the user out.
export async function openTicketedWebSocket(path, purpose) {
  let ticket = takeWsTicket(purpose)
  if (!ticket) {
    const { data } = await api.post('/auth/ws-ticket', { purpose })
    ticket = data.ticket
  }
  const url = buildWebSocketUrl(path, { queryParams: { ticket } })
  if (!url) return null
  return new WebSocket(url)
}
