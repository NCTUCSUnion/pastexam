import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

let requestSuccess
let requestError
let responseSuccess
let responseError

let axiosCreateSpy
let toastAddMock
let routerReplaceMock
let handlerStore
let currentRouteMock
let apiCallMock
let refreshSessionMock

const setupClientModule = async () => {
  handlerStore = {
    request: [],
    requestErr: [],
    response: [],
    responseErr: [],
  }

  // The instance is itself callable: api(config) sends a request again
  apiCallMock = vi.fn()
  axiosCreateSpy = vi.fn(() =>
    Object.assign(apiCallMock, {
      interceptors: {
        request: {
          use: (success, error) => {
            handlerStore.request.push(success)
            handlerStore.requestErr.push(error)
          },
        },
        response: {
          use: (success, error) => {
            handlerStore.response.push(success)
            handlerStore.responseErr.push(error)
          },
        },
      },
    })
  )

  vi.doMock('axios', () => ({
    default: {
      create: axiosCreateSpy,
    },
  }))

  refreshSessionMock = vi.fn(async () => false)
  vi.doMock('@/utils/session', () => ({ refreshSession: refreshSessionMock }))

  toastAddMock = vi.fn()
  vi.doMock('@/utils/toast', () => ({
    getGlobalToast: () => ({ add: toastAddMock }),
  }))

  routerReplaceMock = vi.fn(() => Promise.resolve())
  vi.doMock('@/router', () => ({
    default: {
      currentRoute: currentRouteMock || { value: { path: '/archive' } },
      replace: routerReplaceMock,
    },
  }))

  vi.resetModules()
  await import('@/api/services/client.js')

  requestSuccess = handlerStore.request[0]
  requestError = handlerStore.requestErr[0]
  responseSuccess = handlerStore.response[0]
  responseError = handlerStore.responseErr[0]
}

describe('api client interceptors', () => {
  beforeEach(async () => {
    vi.restoreAllMocks()
    vi.resetModules()
    sessionStorage.clear()
    localStorage.clear()
    currentRouteMock = undefined
    await setupClientModule()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('sets authorization header when token present', () => {
    const config = { headers: {} }
    requestSuccess(config)
    expect(config.headers.Authorization).toBeUndefined()

    sessionStorage.setItem('auth-token', 'token-xyz')
    const configWithToken = { headers: {} }
    expect(requestSuccess(configWithToken).headers.Authorization).toBe('Bearer token-xyz')
  })

  it('does not send a token left in localStorage by older versions', () => {
    localStorage.setItem('auth-token', 'legacy-token')
    const config = { headers: {} }
    expect(requestSuccess(config).headers.Authorization).toBeUndefined()
  })

  it('propagates request errors', async () => {
    const error = new Error('request failed')
    await expect(requestError(error)).rejects.toThrow('request failed')
  })

  it('passes through successful responses', () => {
    const response = { data: 1 }
    expect(responseSuccess(response)).toBe(response)
  })

  it('flags invalid credentials on login failure', async () => {
    const error = {
      response: { status: 401 },
      config: { method: 'post', url: '/auth/login' },
    }
    await expect(responseError(error)).rejects.toBe(error)
    expect(error.isInvalidCredentials).toBe(true)
    expect(toastAddMock).not.toHaveBeenCalled()
  })

  it('handles general unauthorized responses', async () => {
    sessionStorage.setItem('auth-token', 'token-xyz')
    const dispatchSpy = vi.spyOn(window, 'dispatchEvent')
    vi.useFakeTimers()

    const error = {
      response: { status: 401 },
      config: { method: 'get', url: '/api/resource' },
    }

    await expect(responseError(error)).rejects.toBe(error)

    expect(sessionStorage.getItem('auth-token')).toBeNull()
    expect(error.isUnauthorized).toBe(true)
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({
        severity: 'warn',
        summary: '登入階段已過期',
      })
    )
    expect(dispatchSpy).toHaveBeenCalledWith(expect.any(CustomEvent))
    expect(routerReplaceMock).toHaveBeenCalledWith('/')

    vi.runAllTimers()
    dispatchSpy.mockRestore()
  })

  it('sends a request again once with the renewed token', async () => {
    refreshSessionMock.mockResolvedValue(true)
    apiCallMock.mockResolvedValue({ data: 'ok' })
    const config = { method: 'get', url: '/courses', headers: { Authorization: 'Bearer old' } }

    await expect(responseError({ response: { status: 401 }, config })).resolves.toEqual({
      data: 'ok',
    })
    expect(apiCallMock).toHaveBeenCalledTimes(1)
    const retried = apiCallMock.mock.calls[0][0]
    expect(retried).toMatchObject({ method: 'get', url: '/courses' })

    // Still refused: no second round, the user is logged out
    const error = { response: { status: 401 }, config: retried }
    await expect(responseError(error)).rejects.toBe(error)
    expect(refreshSessionMock).toHaveBeenCalledTimes(1)
    expect(apiCallMock).toHaveBeenCalledTimes(1)
    expect(routerReplaceMock).toHaveBeenCalledWith('/')
  })

  it('does not refresh again for a request sent before the last refresh', async () => {
    sessionStorage.setItem('auth-token', 'new')
    apiCallMock.mockResolvedValue({ data: 'ok' })
    const config = { method: 'get', url: '/courses', headers: { Authorization: 'Bearer old' } }

    await responseError({ response: { status: 401 }, config })
    expect(refreshSessionMock).not.toHaveBeenCalled()
    expect(apiCallMock).toHaveBeenCalledTimes(1)
  })

  it('keeps the user logged in when the refresh could not be asked for', async () => {
    sessionStorage.setItem('auth-token', 'old')
    const offline = new Error('Network Error')
    refreshSessionMock.mockRejectedValue(offline)
    const config = { method: 'get', url: '/courses', headers: { Authorization: 'Bearer old' } }

    await expect(responseError({ response: { status: 401 }, config })).rejects.toBe(offline)
    expect(sessionStorage.getItem('auth-token')).toBe('old')
    expect(toastAddMock).not.toHaveBeenCalled()
    expect(routerReplaceMock).not.toHaveBeenCalled()
  })

  it('does not redirect when already on root path', async () => {
    vi.resetModules()
    currentRouteMock = { value: { path: '/', fullPath: '/' } }
    await setupClientModule()

    const error = {
      response: { status: 401 },
      config: { method: 'get', url: '/api/resource' },
    }

    await expect(responseError(error)).rejects.toBe(error)
    expect(routerReplaceMock).not.toHaveBeenCalled()
  })

  it('propagates non-401 errors unchanged', async () => {
    const error = {
      response: { status: 500 },
      config: { method: 'get', url: '/api/resource' },
    }
    await expect(responseError(error)).rejects.toBe(error)
    expect(toastAddMock).not.toHaveBeenCalled()
  })
})
