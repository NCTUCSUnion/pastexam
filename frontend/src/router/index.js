import { createRouter, createWebHistory } from 'vue-router'
import { getCurrentUser, isAuthenticated } from '../utils/auth.js'
import { restoreSession } from '../utils/session.js'
import { loadPage } from '../utils/loadPage.js'
import { keepSharedArchive } from '../utils/sharedArchive.js'
import {
  STORAGE_KEYS,
  getSessionItem,
  removeSessionItem,
  setSessionItem,
} from '../utils/storage.js'

// Opened by the navbar, in the query of the archive page
const PUSH_TARGETS = ['notifications', 'reports']

const routes = [
  {
    path: '/',
    name: 'Home',
    component: () => import(/* webpackChunkName: "home" */ '../views/Home.vue'),
    meta: { requiresGuest: true },
  },
  {
    path: '/archive',
    name: 'Archive',
    component: () => import(/* webpackChunkName: "archive" */ '../views/Archive.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/admin',
    name: 'Admin',
    component: () => import(/* webpackChunkName: "admin" */ '../views/Admin.vue'),
    meta: { requiresAuth: true, requiresAdmin: true },
  },
  {
    path: '/login/callback',
    name: 'LoginCallback',
    component: () => import(/* webpackChunkName: "login-callback" */ '../views/LoginCallback.vue'),
    meta: { requiresGuest: true },
  },
  {
    path: '/terms',
    name: 'TermsOfService',
    component: () => import(/* webpackChunkName: "terms" */ '../views/TermsOfService.vue'),
  },
  {
    path: '/privacy',
    name: 'PrivacyPolicy',
    component: () => import(/* webpackChunkName: "privacy" */ '../views/PrivacyPolicy.vue'),
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'NotFound',
    component: () => import(/* webpackChunkName: "not-found" */ '../views/NotFound.vue'),
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

// The user the page was last shown to, null while logged out
let shownUserId = null

router.beforeEach(async (to) => {
  // The callback finishes a new login, which replaces whatever session there was
  if (!isAuthenticated() && to.name !== 'LoginCallback') await restoreSession()

  const isLoggedIn = isAuthenticated()
  const currentUser = getCurrentUser()

  // Another tab logged in as someone else, and restoring the session made this tab
  // theirs. What is on the page still belongs to the previous user, so start over.
  if (isLoggedIn && shownUserId !== null && currentUser && currentUser.id !== shownUserId) {
    loadPage(to.fullPath)
    return false
  }

  // Opened by the archive page, which the user may have to log in for first
  const isSharedLink = to.name === 'Archive' && keepSharedArchive(to.query)

  const pushTarget = PUSH_TARGETS.find((name) => to.query[name] === 'open')
  if (to.meta.requiresAuth && !isLoggedIn) {
    if (pushTarget) setSessionItem(STORAGE_KEYS.session.PUSH_TARGET, pushTarget)
    return { name: 'Home' }
  }
  if (isSharedLink) {
    return { name: 'Archive', replace: true }
  }
  if (to.meta.requiresGuest && isLoggedIn) {
    return { name: 'Archive' }
  }
  const keptTarget = to.name === 'Archive' && getSessionItem(STORAGE_KEYS.session.PUSH_TARGET)
  if (keptTarget) {
    removeSessionItem(STORAGE_KEYS.session.PUSH_TARGET)
    return { name: 'Archive', query: { [keptTarget]: 'open' }, replace: true }
  }
  if (to.meta.requiresAdmin && (!currentUser || !currentUser.is_admin)) {
    return { name: 'Archive' }
  }
})

router.afterEach(() => {
  shownUserId = isAuthenticated() ? (getCurrentUser()?.id ?? null) : null
})

export default router
