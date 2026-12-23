import { reactive } from 'vue'
import { pushService } from '../api'
import { PUSH_TYPES } from '../constants/push'
import { takeTurn } from './takeTurn'
import { getPushSubscription, isSubscribedWith, subscribeBrowser } from './webPush'

const initialState = () => ({
  loaded: false,
  // null while the server has push notifications disabled
  publicKey: null,
  // { [type]: Boolean } of this device, null when it gets no notifications
  preferences: null,
  // The courses the user subscribed to: { id, name }
  courses: [],
})

const state = reactive(initialState())
// Bumped on logout, so an answer for the previous user is dropped
let generation = 0

// While one tab subscribes this browser, the server does not know it yet and another tab
// would take the subscription for one that was left behind
const LOCK_NAME = 'pastexam-push'

function load() {
  const requested = generation
  return takeTurn(LOCK_NAME, () => loadState(requested))
}

async function loadState(requested) {
  // Logged out while another tab had its turn
  if (requested !== generation) return
  const subscription = await getPushSubscription()
  const { data } = await pushService.getState(subscription?.endpoint ?? null)
  if (requested !== generation) return
  if (subscription && data.public_key && !data.preferences) {
    // Left by someone whose login expired here: they would go on getting theirs
    subscription.unsubscribe().catch(() => {})
  }
  Object.assign(state, {
    loaded: true,
    publicKey: data.public_key,
    preferences: isSubscribedWith(subscription, data.public_key) ? data.preferences : null,
    courses: data.courses,
  })
}

function reset() {
  generation += 1
  Object.assign(state, initialState())
}

// Every type is on until it is turned off
function preferencesOrDefault() {
  return { ...Object.fromEntries(PUSH_TYPES.map(({ key }) => [key, true])), ...state.preferences }
}

// The permission has to be granted already
const enableDevice = (preferences = preferencesOrDefault()) =>
  takeTurn(LOCK_NAME, () => saveDevice(preferences))

async function saveDevice(preferences) {
  const subscription = await subscribeBrowser(state.publicKey)
  await pushService.saveDevice(subscription.toJSON(), preferences)
  state.preferences = { ...preferences }
}

async function disableDevice() {
  const subscription = await getPushSubscription()
  if (subscription) {
    await pushService.removeDevice(subscription.endpoint)
    await subscription.unsubscribe()
  }
  state.preferences = null
}

const isCourseSubscribed = (courseId) => state.courses.some(({ id }) => id === courseId)

async function subscribeCourse(course) {
  await pushService.subscribeCourse(course.id)
  if (!isCourseSubscribed(course.id)) state.courses = [...state.courses, course]
}

async function unsubscribeCourse(courseId) {
  await pushService.unsubscribeCourse(courseId)
  state.courses = state.courses.filter(({ id }) => id !== courseId)
}

export function usePush() {
  return {
    state,
    load,
    reset,
    preferencesOrDefault,
    enableDevice,
    disableDevice,
    isCourseSubscribed,
    subscribeCourse,
    unsubscribeCourse,
  }
}
