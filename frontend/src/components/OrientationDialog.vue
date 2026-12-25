<template>
  <Dialog
    v-model:visible="visible"
    modal
    :draggable="false"
    :style="{ width: '36rem', maxWidth: '95vw' }"
    :autoFocus="false"
    :pt="{ root: { 'aria-label': '校正方向', 'aria-labelledby': null } }"
  >
    <template #header>
      <div class="flex align-items-center gap-2.5">
        <i class="pi pi-refresh text-xl" />
        <div class="text-xl leading-tight font-semibold">校正方向</div>
      </div>
    </template>

    <div class="flex align-items-center gap-2 mb-3">
      <a
        :href="sharedArchiveLink(item.course_id, item.archive_id)"
        target="_blank"
        rel="noopener"
        class="exam-link"
      >
        {{ item.title }}
      </a>
      <Button
        icon="pi pi-chevron-left"
        severity="secondary"
        size="small"
        text
        rounded
        aria-label="上一頁"
        :disabled="!ready || index === 0"
        @click="show(index - 1)"
      />
      <span class="whitespace-nowrap">
        第 {{ pages[index] }} 頁
        <small class="ml-1" style="color: var(--text-secondary)"
          >{{ index + 1 }}/{{ pages.length }}</small
        >
      </span>
      <Button
        icon="pi pi-chevron-right"
        severity="secondary"
        size="small"
        text
        rounded
        aria-label="下一頁"
        :disabled="!ready || index === pages.length - 1"
        @click="show(index + 1)"
      />
    </div>

    <div ref="frame" class="page-frame">
      <span v-if="failed" class="text-500" role="alert">無法載入檔案，請稍後再試</span>
      <ProgressSpinner
        v-else-if="!drawn"
        class="app-progress-spinner"
        :strokeWidth="8"
        aria-label="載入中"
      />
      <canvas v-show="drawn && !failed" ref="canvas"></canvas>
    </div>

    <div class="flex gap-2 mt-3">
      <Button
        label="向左旋轉"
        icon="pi pi-undo"
        severity="secondary"
        size="small"
        :disabled="!drawn"
        @click="turn(3)"
      />
      <Button
        label="向右旋轉"
        icon="pi pi-refresh"
        severity="secondary"
        size="small"
        :disabled="!drawn"
        @click="turn(1)"
      />
      <Button
        v-if="pages.length > 1"
        label="套用到全部"
        icon="pi pi-clone"
        severity="secondary"
        size="small"
        class="ml-auto"
        :disabled="!drawn || !turns[pages[index]]"
        @click="applyToAll"
      />
    </div>

    <template #footer>
      <Button
        label="確認無誤"
        icon="pi pi-check"
        severity="secondary"
        class="mr-auto"
        :disabled="saving"
        @click="save({})"
      />
      <Button label="取消" severity="secondary" :disabled="saving" @click="visible = false" />
      <Button
        label="儲存"
        icon="pi pi-save"
        :loading="saving"
        :disabled="!everySeen"
        @click="save(turns)"
      />
    </template>
  </Dialog>
</template>

<script setup>
// Turns the pages whose direction the site could not tell. The file changes once, after
// every one of them was looked at.
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useToast } from 'primevue/usetoast'
import { archiveService, reportService } from '../api'
import { notifyError } from '../utils/notifyError'
import { openPdf } from '../utils/openPdf'
import { sharedArchiveLink } from '../utils/sharedArchive'

const visible = defineModel('visible', { type: Boolean, default: false })

const props = defineProps({
  item: { type: Object, required: true },
})

const emit = defineEmits(['done'])

const toast = useToast()

const pages = computed(() => props.item.details.pages)
const index = ref(0)
// Quarter turns clockwise by page number
const turns = ref({})
const seen = ref(new Set())
// Whether the file can be asked for pages
const ready = ref(false)
const drawn = ref(false)
const failed = ref(false)
const saving = ref(false)
const frame = ref(null)
const canvas = ref(null)

const everySeen = computed(() => pages.value.every((page) => seen.value.has(page)))

let loadingTask = null
let rendering = null
// An older page that arrives late is not drawn
let drawSeq = 0

function close() {
  drawSeq += 1
  rendering?.cancel()
  loadingTask?.destroy()
  loadingTask = null
}
onBeforeUnmount(close)

async function draw() {
  const request = ++drawSeq
  rendering?.cancel()
  try {
    const document = await loadingTask.promise
    const number = pages.value[index.value]
    const page = await document.getPage(number)
    await nextTick()
    if (request !== drawSeq) return
    const rotation = (page.rotate + 90 * (turns.value[number] ?? 0)) % 360
    const natural = page.getViewport({ scale: 1, rotation })
    const { clientWidth, clientHeight } = frame.value
    const fit = Math.min(clientWidth / natural.width, clientHeight / natural.height)
    const viewport = page.getViewport({ scale: fit * (window.devicePixelRatio || 1), rotation })
    canvas.value.width = viewport.width
    canvas.value.height = viewport.height
    canvas.value.style.width = `${natural.width * fit}px`
    rendering = page.render({ canvas: canvas.value, viewport })
    await rendering.promise
    if (request !== drawSeq) return
    drawn.value = true
    seen.value.add(number)
  } catch (error) {
    if (request !== drawSeq || error?.name === 'RenderingCancelledException') return
    console.error('Failed to show the page:', error)
    failed.value = true
  }
}

watch(
  visible,
  async (open) => {
    close()
    if (!open) return
    index.value = 0
    turns.value = {}
    seen.value = new Set()
    ready.value = false
    drawn.value = false
    failed.value = false
    const { course_id: courseId, archive_id: archiveId } = props.item
    const request = drawSeq
    try {
      const { data } = await archiveService.getArchivePreviewUrl(courseId, archiveId)
      if (request !== drawSeq) return
      loadingTask = openPdf(data.url)
      ready.value = true
      await draw()
    } catch (error) {
      if (request !== drawSeq) return
      console.error('Failed to load the file:', error)
      failed.value = true
    }
  },
  { immediate: true }
)

function show(next) {
  index.value = next
  drawn.value = false
  failed.value = false
  draw()
}

function turn(quarters) {
  const page = pages.value[index.value]
  turns.value[page] = ((turns.value[page] ?? 0) + quarters) % 4
  draw()
}

function applyToAll() {
  const count = turns.value[pages.value[index.value]]
  turns.value = Object.fromEntries(pages.value.map((page) => [page, count]))
}

async function save(chosen) {
  saving.value = true
  try {
    await reportService.turnPages(
      props.item.id,
      Object.fromEntries(pages.value.map((page) => [page, chosen[page] ?? 0]))
    )
    toast.add({ severity: 'success', summary: '處理完成', life: 3000 })
  } catch (error) {
    const alreadyHandled = error?.response?.status === 409
    notifyError(toast, error, {
      log: 'Failed to turn pages:',
      summary: '儲存失敗',
      detail: alreadyHandled ? '這筆事項已由其他管理員處理' : '發生錯誤，請稍後再試',
    })
    if (!alreadyHandled) return
  } finally {
    saving.value = false
  }
  visible.value = false
  emit('done')
}
</script>

<style scoped>
.exam-link {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: var(--p-primary-color);
  text-decoration: none;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.page-frame {
  display: flex;
  align-items: center;
  justify-content: center;
  height: min(22rem, 45vh);
  overflow: hidden;
  border: 1px solid var(--p-content-border-color);
  border-radius: 6px;
}
</style>
