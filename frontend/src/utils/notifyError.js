import { isUnauthorizedError } from './http'

// Logs a failed request and shows an error toast. A 401 gets no toast: the API client has
// already logged the user out and asked them to sign in again.
export function notifyError(toast, error, { log, summary, detail, life = 3000 }) {
  console.error(log, error)
  if (isUnauthorizedError(error)) return
  toast.add({ severity: 'error', summary, detail, life })
}
