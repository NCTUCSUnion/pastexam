<template>
  <div class="p-2 md:p-4">
    <div class="flex flex-column md:flex-row gap-3 mb-4">
      <Select
        v-model="type"
        :options="TYPE_OPTIONS"
        optionLabel="name"
        optionValue="value"
        placeholder="篩選類型"
        showClear
        class="w-full md:w-14rem"
      />
      <Select
        v-model="state"
        :options="STATE_OPTIONS"
        optionLabel="name"
        optionValue="value"
        aria-label="篩選狀態"
        class="w-full md:w-14rem"
      />
    </div>

    <DataTable
      :value="items"
      lazy
      :loading="loading"
      :totalRecords="total"
      :first="first"
      paginator
      :rows="rows"
      :rowsPerPageOptions="[5, 10, 15, 25, 50]"
      tableStyle="min-width: 50rem"
      scrollable
      scrollHeight="65vh"
      @page="onPage"
    >
      <template #empty>
        <div
          v-if="failed"
          class="flex flex-column align-items-center gap-2 py-5 text-500"
          role="alert"
        >
          <i class="pi pi-exclamation-circle text-4xl"></i>
          <span class="text-sm mt-2">無法載入待處理事項，請稍後再試</span>
          <Button label="重試" icon="pi pi-refresh" size="small" text @click="load" />
        </div>
        <template v-else>{{ state === 'pending' ? '目前沒有待處理事項' : '沒有資料' }}</template>
      </template>
      <Column header="類型" style="width: 12%">
        <template #body="{ data }">
          <Tag :severity="getReviewItemType(data.type).severity" class="text-sm">
            {{ getReviewItemType(data.type).label }}
          </Tag>
        </template>
      </Column>
      <Column header="對象" style="width: 24%">
        <template #body="{ data }">
          <a
            v-if="data.archive_id"
            :href="sharedArchiveLink(data.course_id, data.archive_id)"
            target="_blank"
            rel="noopener"
            class="item-link item-text"
          >
            {{ data.title }}
          </a>
          <a
            v-else-if="data.type === DOWNLOADS"
            href="/admin"
            class="item-link item-text"
            @click.prevent="emit('find-user', data.title)"
          >
            {{ data.title }}
          </a>
          <span v-else class="item-text">{{ subjectOf(data) }}</span>
        </template>
      </Column>
      <Column header="內容" style="width: 26%">
        <template #body="{ data }">
          <span class="item-text">{{ contentOf(data) }}</span>
        </template>
      </Column>
      <Column header="來源" style="width: 12%">
        <template #body="{ data }">{{ data.reporter_name || '系統' }}</template>
      </Column>
      <Column header="建立時間" style="width: 14%">
        <template #body="{ data }">
          <span class="text-sm">{{ formatDateTime(data.created_at) }}</span>
        </template>
      </Column>
      <Column header="操作" style="width: 12%">
        <template #body="{ data }">
          <Button
            v-if="data.handled_at"
            icon="pi pi-eye"
            severity="secondary"
            size="small"
            label="檢視"
            @click="openItem(data)"
          />
          <div v-else class="flex gap-2">
            <Button
              v-if="data.type === ORIENTATION"
              icon="pi pi-refresh"
              severity="secondary"
              size="small"
              label="校正方向"
              :disabled="!data.archive_id"
              @click="openOrientation(data)"
            />
            <Button
              v-else-if="data.type === PROCESSING_FAILED"
              icon="pi pi-replay"
              severity="secondary"
              size="small"
              label="重新處理"
              :loading="busyId === data.id"
              @click="processAgain(data)"
            />
            <Button
              v-else-if="data.type === DOWNLOADS"
              icon="pi pi-list"
              severity="secondary"
              size="small"
              label="檢視紀錄"
              @click="emit('show-downloads', data)"
            />
            <Button
              v-else
              icon="pi pi-pencil"
              severity="secondary"
              size="small"
              label="處理"
              @click="openItem(data)"
            />
            <Button
              v-if="isNoticed(data)"
              icon="pi pi-check"
              severity="secondary"
              size="small"
              label="確認無誤"
              :disabled="busyId === data.id"
              @click="confirmFine(data)"
            />
          </div>
        </template>
      </Column>
    </DataTable>

    <Dialog
      v-model:visible="dialogVisible"
      modal
      :draggable="false"
      :header="dialogTitle"
      :style="{ width: '36rem', maxWidth: '90vw' }"
      :autoFocus="false"
      :closeOnEscape="!editVisible"
    >
      <template v-if="opened">
        <dl class="item-details">
          <template v-for="row in detailRows" :key="row.label">
            <dt>{{ row.label }}</dt>
            <dd>
              <a v-if="row.href" :href="row.href" target="_blank" rel="noopener" class="item-link">
                {{ row.value }}
              </a>
              <template v-else>{{ row.value }}</template>
            </dd>
          </template>
        </dl>
        <template v-if="!opened.handled_at">
          <label for="review-result" class="font-semibold">處理結果</label>
          <Textarea
            id="review-result"
            v-model="result"
            class="w-full mt-2"
            rows="3"
            :maxlength="2000"
          />
        </template>
      </template>
      <template #footer>
        <Button
          v-if="opened?.archive_id && !opened.handled_at"
          label="編輯考古題"
          icon="pi pi-pencil"
          severity="secondary"
          class="mr-auto"
          :loading="editPreparing"
          @click="editArchive"
        />
        <Button
          :label="opened?.handled_at ? '關閉' : '取消'"
          severity="secondary"
          @click="dialogVisible = false"
        />
        <Button
          v-if="!opened?.handled_at"
          label="完成"
          icon="pi pi-check"
          :loading="saving"
          :disabled="!result.trim()"
          @click="finish"
        />
      </template>
    </Dialog>

    <OrientationDialog
      v-if="orientationMounted"
      v-model:visible="orientationVisible"
      :item="orientationItem"
      @done="afterHandling"
    />

    <EditArchiveDialog
      v-if="editMounted"
      v-model:visible="editVisible"
      :archive="editing.archive"
      :courseId="editing.courseId"
      :coursesList="editing.coursesList"
      :categoryOptions="CATEGORY_OPTIONS"
      :professors="editing.professors"
      :refresh="refreshAfterEdit"
    />
  </div>
</template>

<script setup>
import { computed, defineAsyncComponent, onMounted, ref, watch } from 'vue'
import { useToast } from 'primevue/usetoast'
import { courseService, reportService } from '../api'
import { CATEGORY_OPTIONS } from '../constants/archive'
import {
  DOWNLOADS,
  MISSING_ARCHIVE,
  ORIENTATION,
  PROCESSING_FAILED,
  REVIEW_ITEM_TYPES,
  SITE_ISSUE,
  WRONG_ARCHIVE,
  describeFailure,
  getReportReason,
  getReviewItemType,
} from '../constants/report'
import { notifyError } from '../utils/notifyError'
import { professorsOf } from '../utils/professors'
import { sharedArchiveLink } from '../utils/sharedArchive'
import { formatDateTime } from '../utils/time'
import { useMountOnce } from '../utils/useMountOnce'

const OrientationDialog = defineAsyncComponent(() => import('./OrientationDialog.vue'))
const EditArchiveDialog = defineAsyncComponent(() => import('./EditArchiveDialog.vue'))

// How many items wait, for the badge on the tab
// `find-user` with a name and `show-downloads` with an item open other tabs of the page
const emit = defineEmits(['pending-count', 'find-user', 'show-downloads'])

const TYPE_OPTIONS = Object.entries(REVIEW_ITEM_TYPES).map(([value, { label }]) => ({
  name: label,
  value,
}))
const STATE_OPTIONS = [
  { name: '待處理', value: 'pending' },
  { name: '已處理', value: 'handled' },
]

const toast = useToast()

const items = ref([])
const total = ref(0)
const loading = ref(false)
const failed = ref(false)
const type = ref(null)
const state = ref('pending')
const first = ref(0)
const rows = ref(10)
// An answer to an earlier filter or page is dropped
let requestSeq = 0

const isNoticed = ({ type }) => [ORIENTATION, PROCESSING_FAILED, DOWNLOADS].includes(type)

const dialogTitle = computed(() => {
  if (opened.value && isNoticed(opened.value)) return '事項內容'
  return opened.value?.handled_at ? '回報內容' : '處理回報'
})

const subjectOf = (item) => (item.type === SITE_ISSUE ? getReportReason(item) : item.title)

function contentOf(item) {
  if (item.type === SITE_ISSUE) return item.title
  if (item.type === WRONG_ARCHIVE) return getReportReason(item)
  if (item.type === ORIENTATION) return `${item.details.pages.length} 頁方向無法判斷`
  if (item.type === PROCESSING_FAILED) return describeFailure(item.details)
  if (item.type === DOWNLOADS) return `單日下載 ${item.details.count} 份`
  return item.description || '—'
}

async function load() {
  const request = ++requestSeq
  loading.value = true
  try {
    const { data } = await reportService.getReviewItems({
      state: state.value,
      type: type.value || undefined,
      page: first.value / rows.value + 1,
      page_size: rows.value,
    })
    if (request !== requestSeq) return
    // The last item of the last page was handled
    if (!data.items.length && first.value > 0) {
      first.value = Math.max(0, first.value - rows.value)
      await load()
      return
    }
    failed.value = false
    items.value = data.items
    total.value = data.total
    if (state.value === 'pending' && !type.value) emit('pending-count', data.total)
  } catch (error) {
    if (request !== requestSeq) return
    failed.value = true
    // Not those of another filter or page
    items.value = []
    notifyError(toast, error, {
      log: '載入待處理事項失敗:',
      summary: '錯誤',
      detail: '載入待處理事項失敗',
    })
  } finally {
    if (request === requestSeq) loading.value = false
  }
}

function onPage(event) {
  first.value = event.first
  rows.value = event.rows
  load()
}

watch([type, state], () => {
  first.value = 0
  load()
})

onMounted(load)

const opened = ref(null)
const dialogVisible = ref(false)
const result = ref('')
const saving = ref(false)

const detailRows = computed(() => {
  const item = opened.value
  if (!item) return []
  const isIssue = item.type === SITE_ISSUE
  return [
    { label: '類型', value: getReviewItemType(item.type).label },
    {
      label: isIssue ? '標題' : '考古題',
      value: item.title,
      href: item.archive_id && sharedArchiveLink(item.course_id, item.archive_id),
    },
    isNoticed(item)
      ? { label: '內容', value: contentOf(item) }
      : item.type !== MISSING_ARCHIVE && { label: '問題類型', value: getReportReason(item) },
    item.description && { label: '說明', value: item.description },
    !isNoticed(item) && { label: '回報者', value: item.reporter_name || '—' },
    { label: '時間', value: formatDateTime(item.created_at) },
    item.details?.page && { label: '頁面', value: item.details.page },
    item.details?.user_agent && { label: '瀏覽器', value: item.details.user_agent },
    item.handled_at && { label: '處理結果', value: item.result },
    item.handled_at && { label: '處理者', value: item.handled_by_name || '—' },
    item.handled_at && { label: '處理時間', value: formatDateTime(item.handled_at) },
  ].filter(Boolean)
})

function openItem(item) {
  opened.value = item
  result.value = ''
  dialogVisible.value = true
}

// Sends an answer. Resolves with whether the item is handled now, by whomever.
async function handle(send, summary = '處理完成') {
  try {
    await send()
    toast.add({ severity: 'success', summary, life: 3000 })
  } catch (error) {
    const alreadyHandled = error?.response?.status === 409
    notifyError(toast, error, {
      log: 'Handle review item error:',
      summary: '處理失敗',
      detail: alreadyHandled ? '這筆事項已由其他管理員處理' : '發生錯誤，請稍後再試',
    })
    return alreadyHandled
  }
  return true
}

async function finish() {
  const { id } = opened.value
  saving.value = true
  const handled = await handle(() => reportService.handleReviewItem(id, result.value))
  saving.value = false
  if (!handled) return
  // Another item may have been opened meanwhile
  if (opened.value.id === id) dialogVisible.value = false
  await afterHandling()
}

// The item whose button was pressed
const busyId = ref(null)

async function handleAtOnce(item, send, summary) {
  busyId.value = item.id
  const handled = await handle(send, summary)
  busyId.value = null
  if (handled) await afterHandling()
}

const confirmFine = (item) =>
  handleAtOnce(item, () => reportService.handleReviewItem(item.id, '確認無誤'))

const processAgain = (item) =>
  handleAtOnce(item, () => reportService.processAgain(item.id), '已排入重新處理')

const orientationItem = ref(null)
const orientationVisible = ref(false)
const orientationMounted = useMountOnce(orientationVisible)

function openOrientation(item) {
  orientationItem.value = item
  orientationVisible.value = true
}

async function afterHandling() {
  await load()
  // The list shows only one type, so its total is not the number that waits
  if (type.value) loadPendingCount()
}

async function loadPendingCount() {
  try {
    const { data } = await reportService.getPendingCount()
    emit('pending-count', data.count)
  } catch (error) {
    console.error('Error counting review items:', error)
  }
}

const editing = ref({ archive: null, courseId: null, coursesList: {}, professors: [] })
const editVisible = ref(false)
const editMounted = useMountOnce(editVisible)
const editPreparing = ref(false)

async function editArchive() {
  const { id, archive_id: archiveId, course_id: courseId } = opened.value
  editPreparing.value = true
  try {
    const [courses, archives] = await Promise.all([
      courseService.listCourses(),
      courseService.getCourseArchives(courseId),
    ])
    if (!dialogVisible.value || opened.value.id !== id) return
    const archive = archives.data.find((item) => item.id === archiveId)
    if (!archive) {
      toast.add({
        severity: 'warn',
        summary: '找不到考古題',
        detail: '這份考古題可能已被移動或刪除',
        life: 3000,
      })
      return
    }
    editing.value = {
      archive: {
        id: archive.id,
        name: archive.name,
        professor: archive.professor,
        type: archive.archive_type,
        hasAnswers: archive.has_answers,
        year: archive.academic_year,
        attachments: archive.attachments,
      },
      courseId,
      coursesList: courses.data,
      professors: professorsOf(archives.data).map((name) => ({ name, code: name })),
    }
    editVisible.value = true
  } catch (error) {
    notifyError(toast, error, {
      log: 'Error loading archive:',
      summary: '載入失敗',
      detail: '無法載入考古題，請稍後再試',
    })
  } finally {
    editPreparing.value = false
  }
}

// The item shows the archive as it is now
async function refreshAfterEdit() {
  await load()
  opened.value = items.value.find(({ id }) => id === opened.value?.id) ?? opened.value
}
</script>

<style scoped>
.item-link {
  color: var(--p-primary-color);
  text-decoration: none;
}

.item-link:hover {
  text-decoration: underline;
}

.item-text {
  display: block;
  max-width: 22rem;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.item-details {
  display: grid;
  grid-template-columns: 5rem 1fr;
  gap: 0.6rem 1rem;
  margin: 0 0 1rem;
}

.item-details dt {
  color: var(--text-secondary);
}

.item-details dd {
  min-width: 0;
  margin: 0;
  white-space: pre-line;
  overflow-wrap: anywhere;
}
</style>
