<template>
  <Dialog
    :visible="localVisible"
    @update:visible="localVisible = $event"
    :style="{ width: 'min(1200px, 95vw)', height: 'min(90vh, 90dvh)' }"
    :contentStyle="{ flex: '1 1 auto' }"
    :modal="true"
    :draggable="false"
    :closeOnEscape="false"
    :dismissableMask="true"
    :maximizable="true"
    tabindex="-1"
    @hide="onHide"
    @keydown.esc="closeWithEscape"
  >
    <template #maximizebutton="{ maximized, maximizeCallback }">
      <Button
        v-if="courseId && archiveId"
        :icon="favorite ? 'pi pi-star-fill' : 'pi pi-star'"
        severity="secondary"
        text
        rounded
        :aria-label="favorite ? '取消收藏' : '收藏'"
        :title="favorite ? '取消收藏' : '收藏'"
        style="width: 2.5rem; height: 2.5rem; padding: 0"
        @click="emit('toggle-favorite')"
      />
      <Button
        v-if="courseId && archiveId"
        icon="pi pi-share-alt"
        severity="secondary"
        text
        rounded
        aria-label="分享"
        title="複製連結"
        style="width: 2.5rem; height: 2.5rem; padding: 0"
        @click="copyLink"
      />
      <Button
        v-if="discussionEnabled"
        :icon="discussionOpen ? 'pi pi-comments' : 'pi pi-comment'"
        severity="secondary"
        text
        rounded
        :aria-label="isMobile ? '開啟討論區' : discussionOpen ? '關閉討論區' : '開啟討論區'"
        style="width: 2.5rem; height: 2.5rem; padding: 0"
        @click="handleDiscussionClick"
      />
      <!-- A phone has no room for it, and the dialog fills nearly all of it anyway -->
      <Button
        v-if="!isMobile"
        :icon="maximized ? 'pi pi-window-minimize' : 'pi pi-window-maximize'"
        severity="secondary"
        text
        rounded
        :aria-label="maximized ? '還原' : '最大化'"
        style="width: 2.5rem; height: 2.5rem; padding: 0"
        @click="maximizeCallback"
      />
    </template>
    <template #header>
      <div class="flex align-items-center gap-2.5 min-w-0">
        <i class="pi pi-file-pdf text-2xl" />
        <div class="flex flex-column min-w-0">
          <div class="text-xl leading-tight truncate" :title="title">
            {{ title }}
          </div>
          <div
            v-if="metaTextItems.length && !isMobile"
            class="text-sm mt-1 flex flex-wrap gap-3"
            style="color: var(--text-secondary)"
          >
            <span v-for="item in metaTextItems" :key="item.key" class="flex align-items-center">
              <i :class="`pi ${item.icon} mr-1`"></i>
              {{ item.value }}
            </span>
          </div>
        </div>
      </div>
    </template>

    <!-- Takes the focus from the page behind, for the exam as soon as it is there -->
    <div
      ref="contentRef"
      tabindex="-1"
      autofocus
      class="w-full h-full flex flex-column"
      @focus="focusExam"
    >
      <div class="flex-1 flex min-h-0">
        <div class="flex-1 flex flex-column min-w-0">
          <div
            v-if="error || pdfError"
            class="flex-1 flex flex-column align-items-center justify-content-center gap-4"
          >
            <i class="pi pi-exclamation-circle text-6xl text-red-500" />
            <div class="text-xl">無法載入預覽</div>
            <div class="text-sm text-gray-600">請嘗試下載檔案查看</div>
          </div>

          <div
            v-else-if="loading || pdfLoading"
            class="flex-1 flex align-items-center justify-content-center"
          >
            <ProgressSpinner class="app-progress-spinner" :strokeWidth="8" aria-label="載入中" />
          </div>

          <div
            v-else-if="pdf && renderPdf"
            class="flex-1 pdf-container"
            ref="pdfContainerRef"
            tabindex="0"
            role="region"
            aria-label="考古題內容"
            @scroll.passive="rememberPlace"
          >
            <div ref="pagesRef" class="pdf-pages">
              <div
                v-for="page in pages"
                :key="page"
                class="pdf-page"
                :style="{ aspectRatio: pageShapes[page] }"
              >
                <VuePDF
                  :key="resizeKey"
                  :pdf="pdf"
                  :page="page"
                  :fitParent="true"
                  @loaded="handlePdfLoaded(page, $event)"
                  @vue:before-unmount="freeCanvas"
                />
              </div>
            </div>
          </div>

          <div v-else class="flex-1 flex align-items-center justify-content-center">
            <ProgressSpinner class="app-progress-spinner" :strokeWidth="8" aria-label="載入中" />
          </div>
        </div>

        <div
          v-if="discussionEnabled && !isMobile"
          class="discussion-wrapper"
          :class="{ 'is-open': discussionOpen, 'is-closed': !discussionOpen }"
        >
          <ArchiveDiscussionPanel
            v-if="discussionPanelMounted"
            :courseId="courseId"
            :archiveId="archiveId"
            :enabled="discussionReady"
            width="100%"
            @desktop-default-open-change="handleDesktopDefaultOpenChange"
          />
        </div>
      </div>
    </div>

    <template #footer>
      <div class="flex gap-2 mr-auto">
        <Button
          v-if="courseId && archiveId"
          label="回報"
          icon="pi pi-flag"
          severity="secondary"
          aria-haspopup="dialog"
          @click="showReport = true"
        />
        <Button
          v-if="attachments.length"
          :label="`附件 (${attachments.length})`"
          icon="pi pi-paperclip"
          severity="secondary"
          aria-haspopup="dialog"
          @click="attachmentsPopover.toggle($event)"
        />
        <Popover ref="attachmentsPopover" class="w-80 max-w-[90vw]" aria-label="附件">
          <AttachmentList :files="attachments" class="max-h-[50vh] overflow-y-auto" />
        </Popover>
      </div>
      <Button
        v-if="showDownload"
        label="下載"
        icon="pi pi-download"
        @click="handleDownload"
        severity="success"
        :loading="downloading"
      />
    </template>
  </Dialog>

  <ReportArchiveDialog
    v-if="reportMounted"
    v-model:visible="showReport"
    :archiveId="archiveId"
    :archiveTitle="[courseName, displayYear, archiveTypeLabel].filter(Boolean).join(' ')"
  />

  <Dialog
    v-if="discussionEnabled"
    :visible="discussionModalVisible"
    @update:visible="discussionModalVisible = $event"
    :modal="true"
    :draggable="false"
    :dismissableMask="true"
    :closeOnEscape="true"
    :style="{ width: 'min(520px, 95vw)', height: 'min(90vh, 90dvh)' }"
    :contentStyle="{ flex: '1 1 auto' }"
    :autoFocus="false"
  >
    <template #header>
      <div class="flex align-items-center gap-2.5">
        <i class="pi pi-comments text-2xl" />
        <div class="text-xl leading-tight">討論區</div>
      </div>
    </template>
    <template #closebutton="{ closeCallback }">
      <Button
        icon="pi pi-cog"
        severity="secondary"
        text
        rounded
        aria-label="暱稱設定"
        style="width: 2.5rem; height: 2.5rem; padding: 0"
        @click="openDiscussionSettings"
      />
      <Button
        icon="pi pi-times"
        severity="secondary"
        text
        rounded
        aria-label="關閉"
        style="width: 2.5rem; height: 2.5rem; padding: 0"
        @click="closeCallback"
      />
    </template>
    <div class="h-full min-h-0">
      <ArchiveDiscussionPanel
        ref="discussionPanelRef"
        :courseId="courseId"
        :archiveId="archiveId"
        :enabled="discussionReady"
        width="100%"
        class="discussion-modal-panel"
        :showHeader="false"
        @desktop-default-open-change="handleDesktopDefaultOpenChange"
      />
    </div>
  </Dialog>
</template>

<script setup>
import { useToast } from 'primevue/usetoast'
import { useBreakpoint } from '../utils/useBreakpoint'
import { ARCHIVE_TYPES } from '../constants/archive'
import {
  computed,
  defineAsyncComponent,
  nextTick,
  onBeforeUnmount,
  ref,
  shallowRef,
  watch,
} from 'vue'
// No '@tato30/vue-pdf/style.css': it only styles the text and annotation layers,
// which are turned off here, so pages render the same without its 130 kB
import { VuePDF } from '@tato30/vue-pdf/minimal'
import { useUnauthorizedEvent } from '../utils/useUnauthorizedEvent'
import ArchiveDiscussionPanel from './ArchiveDiscussionPanel.vue'
import AttachmentList from './AttachmentList.vue'
import { useBackToClose } from '../utils/useBackToClose'
import { useMountOnce } from '../utils/useMountOnce'
import { getBooleanPreference } from '../utils/usePreferences'
import { STORAGE_KEYS } from '../utils/storage'
import { sharedArchiveLink } from '../utils/sharedArchive'
import { trackEvent, EVENTS } from '../utils/analytics'
import { openPdf } from '../utils/openPdf'

const ReportArchiveDialog = defineAsyncComponent(() => import('./ReportArchiveDialog.vue'))

const DESKTOP_DEFAULT_OPEN_KEY = STORAGE_KEYS.local.DISCUSSION_DESKTOP_DEFAULT_OPEN

const props = defineProps({
  visible: {
    type: Boolean,
    required: true,
  },
  courseId: {
    type: [Number, String],
    default: null,
  },
  archiveId: {
    type: [Number, String],
    default: null,
  },
  previewUrl: {
    type: String,
    default: '',
  },
  title: {
    type: String,
    default: '預覽文件',
  },
  academicYear: {
    type: [Number, String, Date],
    default: null,
  },
  archiveType: {
    type: String,
    default: '',
  },
  courseName: {
    type: String,
    default: '',
  },
  professorName: {
    type: String,
    default: '',
  },
  loading: {
    type: Boolean,
    default: false,
  },
  error: {
    type: Boolean,
    default: false,
  },
  favorite: {
    type: Boolean,
    default: false,
  },
  // As { id, name, size }
  attachments: {
    type: Array,
    default: () => [],
  },
  showDownload: {
    type: Boolean,
    default: true,
  },
})

const emit = defineEmits(['update:visible', 'hide', 'error', 'download', 'toggle-favorite'])

useUnauthorizedEvent(() => {
  emit('update:visible', false)
})

const localVisible = computed({
  get: () => props.visible,
  set: (value) => emit('update:visible', value),
})

const defaultDiscussionOpen = (mobile) =>
  mobile ? false : getBooleanPreference(DESKTOP_DEFAULT_OPEN_KEY, true)

const { isMobile } = useBreakpoint()
const discussionOpen = ref(defaultDiscussionOpen(isMobile.value))
// The side panel opens a WebSocket and loads the history, so it is only created once
// it is shown, and kept while it is collapsed so the close animation still has content
const discussionPanelMounted = ref(discussionOpen.value)
watch(discussionOpen, (open) => {
  if (open) discussionPanelMounted.value = true
})
const discussionModalVisible = ref(false)
const discussionPanelRef = ref(null)
const discussionEnabled = computed(() => Boolean(props.courseId) && Boolean(props.archiveId))

const archiveTypeLabel = computed(() => {
  const archiveTypeKey = (props.archiveType || '').trim().toLowerCase()
  return ARCHIVE_TYPES[archiveTypeKey] || (props.archiveType || '').trim()
})

const displayYear = computed(() => {
  if (props.academicYear instanceof Date) return String(props.academicYear.getFullYear())
  return String(props.academicYear ?? '').trim()
})

const showReport = ref(false)
const reportMounted = useMountOnce(showReport)

const metaTextItems = computed(() => {
  const year = displayYear.value
  const courseName = (props.courseName || '').trim()
  const professorName = (props.professorName || '').trim()
  const typeLabel = (archiveTypeLabel.value || '').trim()

  return [
    year ? { key: 'year', icon: 'pi-calendar', value: year } : null,
    courseName ? { key: 'course', icon: 'pi-book', value: courseName } : null,
    professorName ? { key: 'professor', icon: 'pi-user', value: professorName } : null,
    typeLabel ? { key: 'type', icon: 'pi-bookmark', value: typeLabel } : null,
  ].filter(Boolean)
})

useBackToClose(localVisible, () => (localVisible.value = false))
useBackToClose(discussionModalVisible, () => (discussionModalVisible.value = false))
useBackToClose(showReport, () => (showReport.value = false))

// Closes only the preview itself, not together with something on top of it. In a text
// field it must not throw away what was typed.
function closeWithEscape(event) {
  if (event.isComposing || event.target.closest('input, textarea')) return
  if (showReport.value || discussionModalVisible.value || attachmentsPopover.value?.visible) return
  localVisible.value = false
}

const attachmentsPopover = ref(null)
const downloading = ref(false)
const pdfLoading = ref(false)
const pdfError = ref(false)
const renderPdf = ref(false)
// Whether the first page is on screen. The discussion connects after that, so the two
// do not compete for a slow connection.
const pdfShown = ref(false)
const discussionReady = computed(() => pdfShown.value || pdfError.value || props.error)
let resizeObserver = null
let resizeDebounceTimer = null
const pdfContainerRef = ref(null)
const resizeKey = ref(0)

// With the focus, the arrow and page keys scroll the exam right away
const contentRef = ref(null)
const focusExam = () => pdfContainerRef.value?.focus({ preventScroll: true })
watch(pdfContainerRef, () => {
  if (document.activeElement === contentRef.value) focusExam()
})

// Pages are drawn again when the width changes. Until then each keeps its shape, by
// number, and the reader stays at the same place.
const pageShapes = ref({})
const pagesRef = ref(null)
// The page at the top of the view and how much of it is above, from 0 to 1
let place = { page: 0, above: 0 }
let placeWidth = 0

function rememberPlace() {
  const container = pdfContainerRef.value
  // The browser may scroll by itself right after the width has changed
  if (!pagesRef.value || container.clientWidth !== placeWidth) return
  const { top } = container.getBoundingClientRect()
  const shown = [...pagesRef.value.children].map((page) => page.getBoundingClientRect())
  const page = Math.max(
    shown.findIndex(({ bottom }) => bottom > top),
    0
  )
  place = { page, above: Math.max((top - shown[page].top) / shown[page].height || 0, 0) }
}

function returnToPlace() {
  const container = pdfContainerRef.value
  placeWidth = container.clientWidth
  const page = pagesRef.value?.children[place.page]?.getBoundingClientRect()
  if (!page) return
  container.scrollTop +=
    page.top + place.above * page.height - container.getBoundingClientRect().top
}

const currentPdf = computed(() => props.previewUrl || '')
// The loaded document of `currentPdf` and its number of pages, null and 0 until then.
// Loaded here instead of with usePDF, which keeps the previous document until the next
// one arrives: 下載 would then save that one, and a slow one could replace a newer one.
const pdf = shallowRef(null)
const pages = ref(0)

watch(
  currentPdf,
  (url, _previous, onCleanup) => {
    pdf.value = null
    pages.value = 0
    pageShapes.value = {}
    pdfShown.value = false
    pdfError.value = false
    pdfLoading.value = !!url
    if (!url) return

    let current = true
    const task = openPdf(url)
    onCleanup(() => {
      current = false
      task.destroy()
    })
    task.promise.then(
      (document) => {
        if (!current) return
        pages.value = document.numPages
        pdf.value = task
        pdfLoading.value = false
      },
      (error) => {
        if (current) handlePdfError(error)
      }
    )
  },
  { immediate: true }
)

watch(
  () => props.visible,
  async (visible) => {
    renderPdf.value = false
    if (!visible) return

    // PrimeVue Dialog teleports + transitions; defer mounting the PDF renderer until the
    // content is actually attached to the DOM to avoid null `parentNode` errors.
    await nextTick()
    requestAnimationFrame(() => {
      if (props.visible) renderPdf.value = true
    })
  },
  { immediate: true }
)

watch(
  pdfContainerRef,
  (el) => {
    if (resizeObserver) {
      resizeObserver.disconnect()
      resizeObserver = null
    }
    if (resizeDebounceTimer) {
      clearTimeout(resizeDebounceTimer)
      resizeDebounceTimer = null
    }
    if (!el) return
    place = { page: 0, above: 0 }

    const scheduleResizeKeyUpdate = (nextWidth) => {
      if (resizeDebounceTimer) clearTimeout(resizeDebounceTimer)
      resizeDebounceTimer = setTimeout(() => {
        if (!renderPdf.value) return
        if (!el.isConnected) return
        if (resizeKey.value === nextWidth) return
        resizeKey.value = nextWidth
      }, 80)
    }

    resizeObserver = new ResizeObserver((entries) => {
      const entry = entries[0]
      if (!entry) return
      if (!renderPdf.value) return
      if (!el.isConnected) return

      const nextWidth = Math.round(entry.contentRect.width)
      if (!nextWidth) return
      returnToPlace()
      scheduleResizeKeyUpdate(nextWidth)
    })
    resizeObserver.observe(el)

    // PrimeVue Dialog transitions can delay layout; capture a stable initial width.
    requestAnimationFrame(() => {
      if (!renderPdf.value) return
      if (!el.isConnected) return
      const nextWidth = Math.round(el.getBoundingClientRect().width)
      if (!nextWidth) return
      scheduleResizeKeyUpdate(nextWidth)
    })
  },
  { immediate: true }
)

onBeforeUnmount(() => {
  if (resizeObserver) {
    resizeObserver.disconnect()
    resizeObserver = null
  }
  if (resizeDebounceTimer) {
    clearTimeout(resizeDebounceTimer)
    resizeDebounceTimer = null
  }
})

function onHide() {
  pdfLoading.value = false
  pdfError.value = false
  discussionOpen.value = defaultDiscussionOpen(isMobile.value)
  discussionPanelMounted.value = discussionOpen.value
  discussionModalVisible.value = false
  emit('hide')
}

function toggleDiscussion() {
  discussionOpen.value = !discussionOpen.value
}

function handleDiscussionClick() {
  if (isMobile.value) {
    discussionModalVisible.value = true
    return
  }
  toggleDiscussion()
}

function openDiscussionSettings() {
  discussionPanelRef.value?.openNicknameDialog?.()
}

function handleDesktopDefaultOpenChange(isOpen) {
  if (isMobile.value) return
  discussionOpen.value = Boolean(isOpen)
}

watch(isMobile, (mobile) => {
  if (mobile) {
    discussionOpen.value = false
  } else {
    // Back on a wide screen: follow the desktop preference and drop the phone modal
    discussionOpen.value = getBooleanPreference(DESKTOP_DEFAULT_OPEN_KEY, true)
    discussionModalVisible.value = false
  }
})

function handlePdfError(err) {
  console.error('PDF loading failed:', err)
  pdfError.value = true
  pdfLoading.value = false
  emit('error')
}

function handlePdfLoaded(page, { width, height }) {
  pageShapes.value[page] = width / height
  pdfShown.value = true
  pdfLoading.value = false
  pdfError.value = false
}

// Firefox keeps the picture of a canvas long after the page dropped it, which adds up to
// gigabytes for long exams. Without a size there is none.
function freeCanvas({ el }) {
  el.querySelectorAll('canvas').forEach((canvas) => {
    canvas.width = 0
    canvas.height = 0
  })
}

const toast = useToast()

async function copyLink() {
  trackEvent(EVENTS.SHARE_ARCHIVE, { archiveId: props.archiveId })
  try {
    await navigator.clipboard.writeText(sharedArchiveLink(props.courseId, props.archiveId))
    toast.add({
      severity: 'success',
      summary: '複製成功',
      detail: '連結已複製到剪貼簿',
      life: 3000,
    })
  } catch (error) {
    console.error('Copy link error:', error)
    toast.add({
      severity: 'error',
      summary: '複製失敗',
      detail: '瀏覽器不允許複製到剪貼簿',
      life: 3000,
    })
  }
}

// The bytes of the PDF shown, or null when none has loaded, so the parent can save
// them instead of downloading the file a second time
async function getPdfBytes() {
  const task = pdf.value
  if (!task || pdfError.value) return null
  const document = await task.promise
  return document.getData()
}

function handleDownload() {
  downloading.value = true
  emit(
    'download',
    () => {
      downloading.value = false
    },
    getPdfBytes
  )
}
</script>

<style scoped>
.pdf-container {
  width: 100%;
  height: 100%;
  overflow: auto;
  scrollbar-gutter: stable;
  display: flex;
  flex-direction: column;
  background-color: #525659;
}

.pdf-pages {
  width: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}

.pdf-page {
  width: 100%;
  max-width: 100%;
  overflow: hidden;
}

.discussion-wrapper {
  min-width: 0;
  flex: 0 0 auto;
  overflow: hidden;
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  transition:
    width 220ms ease,
    margin-left 220ms ease,
    opacity 220ms ease;
}

.discussion-wrapper :deep(.discussion-panel) {
  height: 100%;
  min-height: 0;
}

.discussion-wrapper.is-open {
  width: min(380px, 40%);
  margin-left: 1rem;
  opacity: 1;
  pointer-events: auto;
}

.discussion-wrapper.is-closed {
  width: 0;
  margin-left: 0;
  opacity: 0;
  pointer-events: none;
}

@media (prefers-reduced-motion: reduce) {
  .discussion-wrapper {
    transition: none;
  }
}

.discussion-modal-panel {
  height: 100%;
}

.discussion-modal-panel :deep(.discussion-panel) {
  height: 100%;
  max-width: none;
  border-radius: 0;
}
</style>
