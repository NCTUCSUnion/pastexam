import { createRouter, createWebHistory } from 'vue-router'
import { getCurrentUser, isAuthenticated } from '../utils/auth.js'
import { restoreSession } from '../utils/session.js'
import { loadPage } from '../utils/loadPage.js'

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

  if (to.meta.requiresAuth && !isLoggedIn) {
    return { name: 'Home' }
  }
  if (to.meta.requiresGuest && isLoggedIn) {
    return { name: 'Archive' }
  }
  if (to.meta.requiresAdmin && (!currentUser || !currentUser.is_admin)) {
    return { name: 'Archive' }
  }
})

router.afterEach(() => {
  shownUserId = isAuthenticated() ? (getCurrentUser()?.id ?? null) : null
})

export default router
