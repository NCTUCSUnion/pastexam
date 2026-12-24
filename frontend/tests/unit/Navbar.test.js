import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { nextTick } from 'vue'
import { flushPromises, shallowMount } from '@vue/test-utils'
import Navbar from '@/components/Navbar.vue'

const localLoginMock = vi.hoisted(() => vi.fn())
const logoutMock = vi.hoisted(() => vi.fn())
const loginRedirectMock = vi.hoisted(() => vi.fn())
const googleRedirectMock = vi.hoisted(() => vi.fn())
const getLoginProvidersMock = vi.hoisted(() => vi.fn(() => Promise.resolve({ google: false })))
const trackEventMock = vi.hoisted(() => vi.fn())
const setTokenMock = vi.hoisted(() => vi.fn())
const getCurrentUserMock = vi.hoisted(() => vi.fn())
const isAuthenticatedMock = vi.hoisted(() => vi.fn())
const toastAddMock = vi.hoisted(() => vi.fn())
const courseServiceListMock = vi.hoisted(() => vi.fn())
const courseServiceClearCacheMock = vi.hoisted(() => vi.fn())
const resetMyArchivesMock = vi.hoisted(() => vi.fn())
const isUnauthorizedErrorMock = vi.hoisted(() => vi.fn(() => false))
const notificationStoreMock = vi.hoisted(() => ({
  state: {
    modalVisible: false,
    centerVisible: false,
    active: [],
    initialized: false,
    loadingActive: false,
    loadedActive: false,
  },
  errors: { active: null },
  initNotifications: vi.fn(),
  refreshActive: vi.fn(),
  resetNotifications: vi.fn(),
  openCenter: vi.fn(),
  markNotificationAsSeen: vi.fn(),
  dismissNotification: vi.fn(),
  latestUnseenNotification: null,
}))

let consoleErrorSpy

vi.mock('@/api', () => ({
  authService: {
    localLogin: localLoginMock,
    logout: logoutMock,
    login: loginRedirectMock,
    loginWithGoogle: googleRedirectMock,
    getLoginProviders: getLoginProvidersMock,
  },
  courseService: {
    listCourses: courseServiceListMock,
    clearCache: courseServiceClearCacheMock,
  },
}))

vi.mock('@/utils/auth.js', async (importOriginal) => ({
  ...(await importOriginal()),
  getCurrentUser: getCurrentUserMock,
  isAuthenticated: isAuthenticatedMock,
  setToken: setTokenMock,
}))

vi.mock('@/utils/useTheme', () => {
  const themeState = { value: false }
  return {
    useTheme: () => ({
      isDarkTheme: themeState,
      toggleTheme: vi.fn(),
    }),
  }
})

vi.mock('vue-router', () => ({
  useRouter: () => ({
    push: vi.fn(),
  }),
}))

vi.mock('primevue/usetoast', () => ({
  useToast: () => ({
    add: toastAddMock,
  }),
}))

vi.mock('@/utils/analytics', () => ({
  trackEvent: trackEventMock,
  EVENTS: {
    TOGGLE_THEME: 'toggle-theme',
    LOGIN: 'login',
    LOGIN_LOCAL: 'login-local',
    LOGOUT: 'logout',
    NAVIGATE_ARCHIVE: 'navigate-archive',
    NAVIGATE_ADMIN: 'navigate-admin',
    OPEN_NOTIFICATION_CENTER: 'open-notification-center',
    OPEN_ISSUE_REPORT: 'open-issue-report',
    SUBMIT_ISSUE_REPORT: 'submit-issue-report',
    OPEN_MORE_ACTIONS_MENU: 'open-more-actions-menu',
  },
}))

vi.mock('@/utils/useNotifications', () => ({
  useNotifications: () => notificationStoreMock,
}))

const getPushSubscriptionMock = vi.hoisted(() => vi.fn(async () => null))
vi.mock('@/utils/webPush', () => ({ getPushSubscription: getPushSubscriptionMock }))
vi.mock('@/utils/useMyArchives', () => ({
  useMyArchives: () => ({ resetMyArchives: resetMyArchivesMock }),
}))

vi.mock('@/utils/http', () => ({
  isUnauthorizedError: isUnauthorizedErrorMock,
}))

vi.mock('@/components/NotificationModal.vue', () => ({
  __esModule: true,
  default: {
    name: 'NotificationModal',
    props: ['visible', 'notification'],
    template: '<div class="notification-modal"></div>',
  },
}))
vi.mock('@/components/NotificationCenterModal.vue', () => ({
  __esModule: true,
  default: {
    name: 'NotificationCenterModal',
    props: ['visible', 'notifications'],
    template: '<div class="notification-center"></div>',
  },
}))

describe('Navbar methods', () => {
  beforeEach(() => {
    consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    trackEventMock.mockReset()
    localLoginMock.mockReset()
    logoutMock.mockReset()
    loginRedirectMock.mockReset()
    googleRedirectMock.mockReset()
    toastAddMock.mockReset()
    notificationStoreMock.state.modalVisible = false
    notificationStoreMock.state.centerVisible = false
    notificationStoreMock.state.active = []
    notificationStoreMock.state.initialized = false
    notificationStoreMock.state.loadingActive = false
    notificationStoreMock.state.loadedActive = false
    notificationStoreMock.resetNotifications.mockReset()
    notificationStoreMock.initNotifications.mockReset()
    notificationStoreMock.openCenter.mockReset()
    notificationStoreMock.markNotificationAsSeen.mockReset()
    notificationStoreMock.latestUnseenNotification = null
    getCurrentUserMock.mockReset()
    isAuthenticatedMock.mockReset()
    setTokenMock.mockReset()
    courseServiceListMock.mockReset()
    isUnauthorizedErrorMock.mockReturnValue(false)
    sessionStorage.clear()
    localStorage.clear()
  })

  afterEach(() => {
    if (consoleErrorSpy) {
      consoleErrorSpy.mockRestore()
    }
  })

  it('toggles theme and tracks event', () => {
    const ctx = {
      isDarkTheme: true,
      toggleTheme: vi.fn(),
      toast: { add: toastAddMock },
      notificationStore: notificationStoreMock,
    }
    Navbar.methods.handleToggleTheme.call(ctx)
    expect(trackEventMock).toHaveBeenCalledWith('toggle-theme', expect.any(Object))
    expect(ctx.toggleTheme).toHaveBeenCalled()
  })

  it('handles local login success and failure', async () => {
    const routerReplace = vi.fn()
    const ctx = {
      username: 'user',
      password: 'pass',
      toast: { add: toastAddMock },
      router: { replace: routerReplace },
      loginVisible: true,
      loading: false,
      checkAuthentication: vi.fn(),
    }

    localLoginMock.mockResolvedValue({ access_token: 'token123' })
    await Navbar.methods.handleLocalLogin.call(ctx)
    expect(localLoginMock).toHaveBeenCalledWith('user', 'pass')
    expect(setTokenMock).toHaveBeenCalledWith('token123')
    expect(routerReplace).toHaveBeenCalledWith('/archive')
    expect(trackEventMock).toHaveBeenCalledWith('login-local', { success: true })

    ctx.username = ''
    ctx.password = ''
    await Navbar.methods.handleLocalLogin.call(ctx)
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({ severity: 'error', summary: '錯誤' })
    )
  })

  it('handles local login rejection with error toast', async () => {
    const routerReplace = vi.fn()
    const ctx = {
      username: 'user',
      password: 'pass',
      toast: { add: toastAddMock },
      router: { replace: routerReplace },
      loginVisible: true,
      loading: false,
      checkAuthentication: vi.fn(),
    }

    toastAddMock.mockClear()
    localLoginMock.mockRejectedValueOnce({ response: { status: 401 } })

    await Navbar.methods.handleLocalLogin.call(ctx)

    expect(trackEventMock).toHaveBeenCalledWith('login-local', { success: false })
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({ summary: '登入失敗', detail: '帳號或密碼錯誤' })
    )
    expect(ctx.loading).toBe(false)

    for (const [error, detail] of [
      [{ response: { status: 429 } }, '登入失敗次數過多，請稍後再試'],
      [new Error('Network Error'), '發生錯誤，請稍後再試'],
    ]) {
      localLoginMock.mockRejectedValueOnce(error)
      await Navbar.methods.handleLocalLogin.call(ctx)
      expect(toastAddMock).toHaveBeenLastCalledWith(
        expect.objectContaining({ summary: '登入失敗', detail })
      )
    }

    // Enter pressed again while the first login is on its way
    localLoginMock.mockClear()
    await Navbar.methods.handleLocalLogin.call({ ...ctx, loading: true })
    expect(localLoginMock).not.toHaveBeenCalled()
  })

  it('opens login dialog and tracks dialog event', () => {
    const ctx = {
      loginVisible: false,
    }

    Navbar.methods.openLoginDialog.call(ctx)

    expect(ctx.loginVisible).toBe(true)
    expect(trackEventMock).toHaveBeenCalledWith('login', { type: 'dialog-open' })
  })

  it('handles logout flow and cleans storage', async () => {
    const routerPush = vi.fn()
    const ctx = {
      toast: { add: toastAddMock },
      notificationStore: notificationStoreMock,
      $router: { push: routerPush },
      isAuthenticated: true,
      userData: { name: 'Alice' },
    }
    sessionStorage.setItem('auth-token', 'abc')
    localStorage.setItem('auth-token', 'legacy')
    localStorage.setItem('selected-subject', 'xyz')

    await Navbar.methods.handleLogout.call(ctx)
    expect(logoutMock).toHaveBeenCalled()
    expect(trackEventMock).toHaveBeenCalledWith('logout', { success: true })
    expect(sessionStorage.getItem('auth-token')).toBeNull()
    expect(localStorage.getItem('auth-token')).toBeNull()
    expect(localStorage.getItem('selected-subject')).toBeNull()
    expect(routerPush).toHaveBeenCalledWith('/')
  })

  it('stays logged in, to try again, when logging out fails', async () => {
    const routerPush = vi.fn()
    const ctx = {
      toast: { add: toastAddMock },
      notificationStore: notificationStoreMock,
      $router: { push: routerPush },
      isAuthenticated: true,
      userData: { name: 'Alice' },
    }

    sessionStorage.setItem('auth-token', 'abc')
    logoutMock.mockRejectedValueOnce(new Error('fail'))

    await Navbar.methods.handleLogout.call(ctx)

    expect(trackEventMock).toHaveBeenCalledWith('logout', { success: false })
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({
        severity: 'error',
        detail: '登出未完成，請檢查網路後再試一次',
      })
    )
    expect(routerPush).not.toHaveBeenCalled()
    expect(ctx.isAuthenticated).toBe(true)
    expect(sessionStorage.getItem('auth-token')).toBe('abc')

    // The second click gets through
    await Navbar.methods.handleLogout.call(ctx)
    expect(routerPush).toHaveBeenCalledWith('/')
    expect(sessionStorage.getItem('auth-token')).toBeNull()
  })

  it('tells the server which browser logs out', async () => {
    getPushSubscriptionMock.mockResolvedValueOnce({ endpoint: 'https://fcm.googleapis.com/abc' })
    const ctx = { toast: { add: toastAddMock }, $router: { push: vi.fn() } }
    await Navbar.methods.handleLogout.call(ctx)
    expect(logoutMock).toHaveBeenCalledWith('https://fcm.googleapis.com/abc')
  })

  it('opens the notification center from a push notification', () => {
    const ctx = {
      checkAuthentication: vi.fn(),
      openNotificationCenter: vi.fn(),
      isAuthenticated: true,
      $route: { path: '/archive', query: { notifications: 'open' } },
      $router: { replace: vi.fn() },
    }
    const { handler } = Navbar.watch.$route
    handler.call(ctx)
    expect(ctx.openNotificationCenter).toHaveBeenCalledTimes(1)
    // A reload does not open it again
    expect(ctx.$router.replace).toHaveBeenCalledWith({ path: '/archive' })

    handler.call({ ...ctx, $route: { path: '/archive', query: {} } })
    handler.call({ ...ctx, isAuthenticated: false })
    expect(ctx.openNotificationCenter).toHaveBeenCalledTimes(1)
  })

  it('opens the reports of the user from a push notification', () => {
    const ctx = {
      checkAuthentication: vi.fn(),
      openIssueReportDialog: vi.fn(),
      isAuthenticated: true,
      $route: { path: '/archive', query: { reports: 'open' } },
      $router: { replace: vi.fn() },
    }
    Navbar.watch.$route.handler.call(ctx)
    expect(ctx.openIssueReportDialog).toHaveBeenCalledWith('mine')
    expect(ctx.$router.replace).toHaveBeenCalledWith({ path: '/archive' })
  })

  it('opens notification center with auth guard', async () => {
    const ctx = {
      toast: { add: toastAddMock },
      notificationStore: notificationStoreMock,
      isAuthenticated: false,
    }
    await Navbar.methods.openNotificationCenter.call(ctx, 'navbar')
    expect(toastAddMock).toHaveBeenCalled()

    ctx.isAuthenticated = true
    await Navbar.methods.openNotificationCenter.call(ctx, 'navbar')
    expect(notificationStoreMock.openCenter).toHaveBeenCalled()
    expect(trackEventMock).toHaveBeenCalledWith('open-notification-center', { from: 'navbar' })
  })

  it('handles notification modal visibility helpers', () => {
    const ctx = {
      notificationStore: notificationStoreMock,
    }
    Navbar.methods.handleNotificationModalVisible.call(ctx, true)
    expect(notificationStoreMock.state.modalVisible).toBe(true)

    Navbar.methods.handleNotificationDismiss.call(ctx, { id: 1 })
    expect(notificationStoreMock.dismissNotification).toHaveBeenCalledWith({ id: 1 })

    Navbar.methods.handleNotificationCenterVisible.call(ctx, true)
    expect(notificationStoreMock.state.centerVisible).toBe(true)

    Navbar.methods.handleNotificationDetailSeen.call(ctx, { id: 2 })
    expect(notificationStoreMock.markNotificationAsSeen).toHaveBeenCalledWith({ id: 2 })
  })

  it('toggles more actions menu and invokes menu actions', () => {
    const toggleSpy = vi.fn()
    const hideSpy = vi.fn()
    const actionSpy = vi.fn()
    const ctx = {
      moreActions: [actionSpy],
      $refs: {
        moreActionsMenu: {
          toggle: toggleSpy,
          hide: hideSpy,
        },
      },
      isDesktopView: true,
    }
    Navbar.methods.toggleMoreActions.call(ctx, {})
    expect(toggleSpy).toHaveBeenCalled()
    expect(trackEventMock).toHaveBeenCalledWith('open-more-actions-menu', {
      items: 1,
      viewport: 'desktop',
    })

    Navbar.methods.invokeMenuAction.call(ctx, actionSpy)
    expect(hideSpy).toHaveBeenCalled()
    expect(actionSpy).toHaveBeenCalled()

    toggleSpy.mockClear()
    trackEventMock.mockClear()
    Navbar.methods.toggleMoreActions.call({
      moreActions: [],
      $refs: ctx.$refs,
      isDesktopView: false,
    })
    expect(toggleSpy).not.toHaveBeenCalled()
    expect(trackEventMock).not.toHaveBeenCalled()

    hideSpy.mockClear()
    Navbar.methods.invokeMenuAction.call(ctx, 'not-a-function')
    expect(hideSpy).toHaveBeenCalled()
  })

  it('checks authentication and updates user data', () => {
    isAuthenticatedMock.mockReturnValue(true)
    getCurrentUserMock.mockReturnValue({ name: 'Alice' })

    const ctx = {
      isAuthenticated: false,
      userData: null,
    }

    Navbar.methods.checkAuthentication.call(ctx)
    expect(ctx.isAuthenticated).toBe(true)
    expect(ctx.userData.name).toBe('Alice')
  })

  it('handles authentication fallback cases', () => {
    const ctx = {
      isAuthenticated: true,
      userData: { name: 'Bob' },
    }

    isAuthenticatedMock.mockReturnValue(true)
    getCurrentUserMock.mockReturnValueOnce(null)

    Navbar.methods.checkAuthentication.call(ctx)
    expect(ctx.isAuthenticated).toBe(false)
    expect(ctx.userData).toBeNull()

    isAuthenticatedMock.mockReturnValue(false)
    Navbar.methods.checkAuthentication.call(ctx)
    expect(ctx.isAuthenticated).toBe(false)
    expect(ctx.userData).toBeNull()
  })

  it('manages issue dialogs and navigation actions', () => {
    const routerPush = vi.fn()
    const ctx = {
      isAuthenticated: true,
      $router: { push: routerPush },
      issueReportVisible: false,
      notificationStore: notificationStoreMock,
    }

    Navbar.methods.handleTitleClick.call(ctx)
    expect(routerPush).toHaveBeenCalledWith('/archive')

    Navbar.methods.handleNavigateAdmin.call(ctx)
    expect(routerPush).toHaveBeenCalledWith('/admin')

    Navbar.methods.openIssueReportDialog.call(ctx)
    expect(trackEventMock).toHaveBeenCalledWith('open-issue-report')
    expect(ctx.issueReportVisible).toBe(true)
  })

  it('leads guests from the title to the home page', () => {
    const routerPush = vi.fn()
    Navbar.methods.handleTitleClick.call({
      isAuthenticated: false,
      $router: { push: routerPush },
    })

    expect(routerPush).toHaveBeenCalledWith('/')
  })

  it('starts Google login and closes the login dialog', () => {
    const ctx = { loginVisible: true }
    Navbar.methods.handleGoogleLogin.call(ctx)
    expect(googleRedirectMock).toHaveBeenCalled()
    expect(ctx.loginVisible).toBe(false)
  })

  it('reads the optional login providers', async () => {
    const ctx = { googleLoginEnabled: false }
    getLoginProvidersMock.mockResolvedValueOnce({ google: true })
    await Navbar.methods.loadLoginProviders.call(ctx)
    expect(ctx.googleLoginEnabled).toBe(true)

    getLoginProvidersMock.mockRejectedValueOnce(new Error('offline'))
    ctx.loginProvidersRequested = true
    await Navbar.methods.loadLoginProviders.call(ctx)
    expect(ctx.googleLoginEnabled).toBe(false)
    // Opening the login dialog asks again
    expect(ctx.loginProvidersRequested).toBe(false)
  })

  it('asks for the login providers once, when the login dialog opens at the latest', () => {
    const ctx = {
      loginDialogMounted: false,
      loginProvidersRequested: false,
      loadLoginProviders: vi.fn(),
      requestLoginProviders: Navbar.methods.requestLoginProviders,
    }
    Navbar.watch.loginVisible.handler.call(ctx, false)
    expect(ctx.loadLoginProviders).not.toHaveBeenCalled()
    expect(ctx.loginDialogMounted).toBe(false)

    Navbar.watch.loginVisible.handler.call(ctx, true)
    Navbar.watch.loginVisible.handler.call(ctx, true)
    expect(ctx.loginDialogMounted).toBe(true)
    expect(ctx.loadLoginProviders).toHaveBeenCalledTimes(1)
  })

  it('handles OAuth login shortcut', () => {
    const ctx = {
      loginVisible: true,
    }
    Navbar.methods.handleOAuthLogin.call(ctx)
    expect(loginRedirectMock).toHaveBeenCalled()
    expect(ctx.loginVisible).toBe(false)
  })

  it('computes menu helpers correctly', () => {
    const pendingCtx = {
      notificationStore: { latestUnseenNotification: { value: { id: 99 } } },
    }
    expect(Navbar.computed.pendingNotification.call(pendingCtx)).toEqual({ id: 99 })
    pendingCtx.notificationStore.latestUnseenNotification = null
    expect(Navbar.computed.pendingNotification.call(pendingCtx)).toBeNull()

    const actionsCtxDesktop = {
      isAuthenticated: true,
      userData: { is_admin: true },
      isDesktopView: true,
      invokeMenuAction: vi.fn((handler) => handler()),
      openNotificationCenter: vi.fn(),
      openIssueReportDialog: vi.fn(),
      handleNavigateAdmin: vi.fn(),
      handleLogout: vi.fn(),
    }
    const actionsDesktop = Navbar.computed.moreActions.call(actionsCtxDesktop)
    expect(actionsDesktop.map((action) => action.label)).toEqual([
      '公告中心',
      '問題回報',
      '系統管理',
    ])
    actionsDesktop[0].command()
    expect(actionsCtxDesktop.invokeMenuAction).toHaveBeenCalled()
    expect(actionsCtxDesktop.openNotificationCenter).toHaveBeenCalled()

    const actionsCtxMobile = {
      isAuthenticated: true,
      userData: { is_admin: true },
      isDesktopView: false,
      invokeMenuAction: vi.fn((handler) => handler()),
      openNotificationCenter: vi.fn(),
      openIssueReportDialog: vi.fn(),
      handleNavigateAdmin: vi.fn(),
      handleLogout: vi.fn(),
    }
    const actionsMobile = Navbar.computed.moreActions.call(actionsCtxMobile)
    expect(actionsMobile).toHaveLength(5)
    expect(actionsMobile[3]).toHaveProperty('separator')
    expect(actionsMobile[4].label).toBe('登出')
  })

  it('returns empty menu actions when unauthenticated', () => {
    const actionsCtx = {
      isAuthenticated: false,
    }

    expect(Navbar.computed.moreActions.call(actionsCtx)).toEqual([])
  })

  it('reacts to authentication watcher changes', async () => {
    const initSpy = vi.fn()
    const ctx = {
      notificationStore: notificationStoreMock,
      initializeNotifications: initSpy,
    }

    courseServiceClearCacheMock.mockClear()
    await Navbar.watch.isAuthenticated.call(ctx, true)
    expect(initSpy).toHaveBeenCalled()
    expect(courseServiceClearCacheMock).toHaveBeenCalledTimes(1)
    expect(notificationStoreMock.resetNotifications).not.toHaveBeenCalled()

    await Navbar.watch.isAuthenticated.call(ctx, false)
    expect(notificationStoreMock.resetNotifications).toHaveBeenCalledTimes(1)
    expect(courseServiceClearCacheMock).toHaveBeenCalledTimes(2)
    expect(resetMyArchivesMock).toHaveBeenCalledTimes(1)
  })

  it('renders template states for authentication transitions', async () => {
    const setIntervalSpy = vi.spyOn(window, 'setInterval').mockImplementation(() => 1)
    const baseData = Navbar.data ? Navbar.data.call({}) : {}
    const globalConfig = {
      stubs: {
        Button: {
          name: 'ButtonStub',
          props: ['icon', 'label', 'ariaLabel'],
          template:
            '<button :data-icon="icon" :data-label="label" :data-testid="ariaLabel || icon" @click="$emit(\'click\', $event)"><slot /></button>',
        },
        Dialog: {
          name: 'DialogStub',
          props: ['visible'],
          emits: ['update:visible'],
          template: '<div v-if="visible" class="dialog"><slot /></div>',
        },
        Menu: {
          name: 'MenuStub',
          props: ['model', 'popup'],
          template: '<div data-testid="menu"></div>',
        },
        NotificationModal: false,
        NotificationCenterModal: false,
        Select: { name: 'SelectStub', template: '<select><slot /></select>' },
        InputText: { name: 'InputTextStub', template: '<input />' },
        Textarea: { name: 'TextareaStub', template: '<textarea></textarea>' },
        FloatLabel: {
          name: 'FloatLabelStub',
          template: '<div><slot /><slot name="label" /></div>',
        },
        Password: { name: 'PasswordStub', template: '<input type="password" />' },
        Divider: { name: 'DividerStub', template: '<div class="divider"><slot /></div>' },
      },
      mocks: {
        $route: { path: '/archive' },
        $router: { push: vi.fn() },
      },
    }

    const unauthWrapper = shallowMount(Navbar, {
      global: globalConfig,
      data() {
        return { ...baseData }
      },
    })

    await nextTick()

    expect(unauthWrapper.find('[data-icon="pi pi-sign-in"]').exists()).toBe(true)
    expect(unauthWrapper.find('[data-icon="pi pi-sign-out"]').exists()).toBe(false)
    // Known before the login dialog opens, so that its buttons appear together
    expect(getLoginProvidersMock).toHaveBeenCalledTimes(1)
    expect(unauthWrapper.findComponent({ name: 'NotificationCenterModal' }).exists()).toBe(false)

    unauthWrapper.unmount()

    notificationStoreMock.latestUnseenNotification = { value: { id: 1 } }
    notificationStoreMock.state.modalVisible = true
    notificationStoreMock.state.centerVisible = true

    isAuthenticatedMock.mockReturnValue(true)
    getCurrentUserMock.mockReturnValue({ name: 'Alice', is_admin: true })

    const authWrapper = shallowMount(Navbar, {
      global: globalConfig,
      data() {
        return { ...baseData }
      },
    })

    await flushPromises()

    expect(authWrapper.find('[data-icon="pi pi-sign-in"]').exists()).toBe(false)
    expect(authWrapper.find('[data-icon="pi pi-sign-out"]').exists()).toBe(true)
    // Lazily loaded modals are stubbed by shallowMount, so match them by name
    expect(authWrapper.findComponent({ name: 'NotificationModal' }).exists()).toBe(true)
    expect(authWrapper.findComponent({ name: 'NotificationCenterModal' }).exists()).toBe(true)

    // Icon-only buttons have names and the title can be reached with the keyboard
    expect(authWrapper.find('[data-testid="切換課程列表"]').exists()).toBe(true)
    expect(authWrapper.find('[data-testid$="色主題"]').exists()).toBe(true)
    const title = authWrapper.find('button.clickable-title')
    expect(title.attributes('type')).toBe('button')
    expect(title.text()).toContain('交大資工考古題系統')

    const menuProps = authWrapper.getComponent({ name: 'MenuStub' }).props('model')
    expect(Array.isArray(menuProps)).toBe(true)
    expect(menuProps.length).toBeGreaterThan(0)

    authWrapper.unmount()
    notificationStoreMock.latestUnseenNotification = null
    setIntervalSpy.mockRestore()
  })
})
