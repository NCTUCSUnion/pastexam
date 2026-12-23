<template>
  <div>
    <div class="log-filters mb-4">
      <div class="relative">
        <i class="pi pi-search search-icon"></i>
        <InputText v-model="targetQuery" placeholder="搜尋對象" class="w-full pl-6" />
      </div>
      <div class="relative">
        <i class="pi pi-user search-icon"></i>
        <InputText v-model="userQuery" placeholder="搜尋使用者" class="w-full pl-6" />
      </div>
      <Select
        v-model="action"
        :options="ACTION_OPTIONS"
        optionLabel="name"
        optionValue="value"
        placeholder="操作類型"
        showClear
      />
      <Select
        v-model="success"
        :options="resultOptions"
        optionLabel="name"
        optionValue="value"
        placeholder="結果"
        showClear
      />
      <Select
        v-model="range"
        :options="rangeOptions"
        optionLabel="name"
        optionValue="value"
        aria-label="時間範圍"
      />
      <DatePicker
        v-if="range === CUSTOM_RANGE"
        v-model="customDates"
        selectionMode="range"
        dateFormat="yy/mm/dd"
        :manualInput="false"
        showIcon
        placeholder="選擇日期"
        class="custom-range"
      />
    </div>

    <!-- Paging and search are done by the API -->
    <DataTable
      :value="records"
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
      @row-click="openRecord($event.data)"
    >
      <Column header="時間">
        <template #body="{ data }">
          <!-- The whole row opens the details; this is how the keyboard gets there -->
          <button type="button" class="log-time" @click.stop="openRecord(data)">
            {{ formatTimeOfYear(data.created_at) }}
          </button>
        </template>
      </Column>
      <Column header="使用者">
        <template #body="{ data }">{{ data.user_name ?? '—' }}</template>
      </Column>
      <Column header="操作類型">
        <template #body="{ data }">{{ getActionName(data.action) }}</template>
      </Column>
      <Column header="對象">
        <template #body="{ data }">
          <a
            v-if="data.target_now"
            :href="targetHref(data)"
            class="log-link"
            @click.prevent.stop="openTarget(data)"
            >{{ data.target_name }}</a
          >
          <template v-else>{{ data.target_name ?? '—' }}</template>
        </template>
      </Column>
      <Column header="內容">
        <template #body="{ data }">
          <div class="log-summary">{{ summarize(data) }}</div>
        </template>
      </Column>
      <Column header="結果">
        <template #body="{ data }">
          <Tag :severity="data.success ? 'success' : 'danger'" class="text-sm">
            {{ data.success ? '成功' : '失敗' }}
          </Tag>
        </template>
      </Column>
      <Column header="IP">
        <template #body="{ data }">{{ data.ip ?? '—' }}</template>
      </Column>
    </DataTable>

    <Dialog
      v-model:visible="showRecord"
      modal
      :draggable="false"
      :header="opened ? getActionName(opened.action) : ''"
      :style="{ width: '25rem', maxWidth: '90vw' }"
      :autoFocus="false"
    >
      <template v-if="opened">
        <dl class="log-details">
          <dt>結果</dt>
          <dd>
            <Tag :severity="opened.success ? 'success' : 'danger'" class="text-sm">
              {{ opened.success ? '成功' : '失敗' }}
            </Tag>
          </dd>
          <template v-if="!opened.success">
            <dt>原因</dt>
            <dd>{{ describeReason(opened) }}</dd>
          </template>
          <dt>時間</dt>
          <dd>{{ formatFullTime(opened.created_at) }}</dd>
          <dt>使用者</dt>
          <dd>
            <a
              v-if="opened.user_now"
              href="/admin"
              class="log-link"
              @click.prevent="find('user', opened.user_now)"
              >{{ opened.user_name }}</a
            >
            <template v-else>{{ opened.user_name ?? '—' }}</template>
          </dd>
          <template v-if="opened.target_name">
            <dt>對象</dt>
            <dd>
              <a
                v-if="opened.target_now"
                :href="targetHref(opened)"
                class="log-link"
                @click.prevent="openTarget(opened)"
                >{{ opened.target_name }}</a
              >
              <template v-else>{{ opened.target_name }}</template>
            </dd>
          </template>
          <template v-if="opened.action === 'login'">
            <dt>登入方式</dt>
            <dd>{{ getProviderName(opened.details.provider) }}</dd>
          </template>
          <template v-else-if="openedContent">
            <dt>內容</dt>
            <dd>{{ openedContent }}</dd>
          </template>
          <template v-if="openedArchives">
            <dt>考古題</dt>
            <dd>{{ openedArchives }}</dd>
          </template>
          <dt>IP</dt>
          <dd>{{ opened.ip ?? '—' }}</dd>
          <dt>裝置</dt>
          <dd>{{ opened.device ?? '—' }}</dd>
        </dl>

        <DataTable v-if="opened.details.changes" :value="describeChanges(opened)" class="mt-3">
          <Column field="field" header="欄位"></Column>
          <Column field="old" header="修改前" bodyClass="log-value"></Column>
          <Column field="new" header="修改後" bodyClass="log-value"></Column>
        </DataTable>
        <DataTable v-if="opened.details.files" :value="opened.details.files" class="mt-3">
          <Column field="name" header="檔案" bodyClass="log-value"></Column>
          <Column header="大小">
            <template #body="{ data }">{{ formatFileSize(data.size) }}</template>
          </Column>
          <Column header="掃描結果">
            <template #body="{ data }">
              <span :class="{ 'scan-failed': data.result === 'failed' }">
                {{ getScanResultName(data.result) }}
              </span>
            </template>
          </Column>
        </DataTable>
      </template>
      <template v-if="opened && (isAboutExam(opened) || opened.user_name)" #footer>
        <Button
          v-if="isAboutExam(opened)"
          label="這份考古題的紀錄"
          icon="pi pi-filter"
          severity="secondary"
          @click="showOnlyExam(opened)"
        />
        <Button
          v-else
          label="這位使用者的紀錄"
          icon="pi pi-filter"
          severity="secondary"
          @click="showOnlyUser(opened)"
        />
      </template>
    </Dialog>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useToast } from 'primevue/usetoast'
import { getOperationLogs } from '../api'
import { formatFileSize } from '../utils/fileSize'
import { notifyError } from '../utils/notifyError'
import {
  ACTION_OPTIONS,
  describeChanges,
  describeReason,
  getActionName,
  getProviderName,
  getScanResultName,
  summarize,
} from '../utils/operationLog'
import { sharedArchiveLink } from '../utils/sharedArchive'
import { formatFullTime, formatTimeOfYear } from '../utils/taiwanTime'

const props = defineProps({
  // Whether the tab is shown; it stays mounted behind the others
  active: { type: Boolean, default: true },
  // Shows only what one user did on one day: { user: { id, name }, action, day }
  request: { type: Object, default: null },
})

// Asks the page to show a course, user or notification in its own tab: (type, name)
const emit = defineEmits(['find'])

const router = useRouter()
const toast = useToast()

const resultOptions = [
  { name: '成功', value: true },
  { name: '失敗', value: false },
]

const CUSTOM_RANGE = 'custom'
const rangeOptions = [
  { name: '今天', value: 1 },
  { name: '近 7 天', value: 7 },
  { name: '近 30 天', value: 30 },
  { name: '自訂範圍', value: CUSTOM_RANGE },
]

const targetQuery = ref('')
const userQuery = ref('')
const action = ref(null)
const success = ref(null)
const range = ref(7)
const customDates = ref(null)
// Set by the buttons in the dialog: exactly this exam or user, for as long as the search
// field still holds its name
const exactTarget = ref(null)
const exactUser = ref(null)

const records = ref([])
const total = ref(0)
const first = ref(0)
const rows = ref(10)
const loading = ref(false)
const opened = ref(null)
const showRecord = ref(false)
let requestSeq = 0
let searchTimer = null

const toDay = (date) =>
  [date.getFullYear(), date.getMonth() + 1, date.getDate()]
    .map((part) => String(part).padStart(2, '0'))
    .join('-')

const isRangeChosen = () => range.value !== CUSTOM_RANGE || Boolean(customDates.value?.[1])

function listParams() {
  const params = { page: Math.floor(first.value / rows.value) + 1, page_size: rows.value }
  if (range.value === CUSTOM_RANGE) {
    const [start, end] = customDates.value
    Object.assign(params, { start: toDay(start), end: toDay(end) })
  } else {
    params.days = range.value
  }
  if (exactTarget.value?.name === targetQuery.value) {
    Object.assign(params, { target_type: 'archive', target_id: exactTarget.value.id })
  } else if (targetQuery.value.trim()) {
    params.target = targetQuery.value.trim()
  }
  if (exactUser.value?.name === userQuery.value) params.user_id = exactUser.value.id
  else if (userQuery.value.trim()) params.user = userQuery.value.trim()
  if (action.value) params.action = action.value
  if (success.value !== null) params.success = success.value
  return params
}

// `quiet`: a refresh of rows already shown, without the loading state or an error toast
async function load({ quiet = false } = {}) {
  clearTimeout(searchTimer)
  // Between the first and the last day of a new range
  if (!isRangeChosen()) return
  // Ignore responses that arrive after a newer request was made
  const requestId = ++requestSeq
  if (!quiet) loading.value = true
  try {
    const { data } = await getOperationLogs(listParams())
    if (requestId !== requestSeq) return
    records.value = data.items
    total.value = data.total
  } catch (error) {
    if (requestId !== requestSeq) return
    if (quiet) console.error('重新整理操作紀錄失敗:', error)
    else
      notifyError(toast, error, {
        log: '載入操作紀錄失敗:',
        summary: '錯誤',
        detail: '載入操作紀錄失敗',
      })
  } finally {
    if (requestId === requestSeq) loading.value = false
  }
}

function loadFromFirstPage() {
  first.value = 0
  load()
}

function onPage(event) {
  first.value = event.first
  rows.value = event.rows
  load()
}

function showOnly({ target = null, user = null }) {
  showRecord.value = false
  exactTarget.value = target
  exactUser.value = user
  targetQuery.value = target?.name ?? ''
  userQuery.value = user?.name ?? ''
  action.value = null
  success.value = null
}

watch(
  () => props.request,
  (request) => {
    if (!request) return
    showOnly({ user: request.user })
    action.value = request.action
    const [year, month, day] = request.day.split('-').map(Number)
    const date = new Date(year, month - 1, day)
    range.value = CUSTOM_RANGE
    customDates.value = [date, date]
  },
  { immediate: true }
)

watch([targetQuery, userQuery], () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(loadFromFirstPage, 300)
})
watch([action, success, range, customDates, exactTarget, exactUser], loadFromFirstPage)
watch(
  () => props.active,
  (active) => {
    if (active) load({ quiet: true })
  }
)
load()

onBeforeUnmount(() => clearTimeout(searchTimer))

function openRecord(record) {
  opened.value = record
  showRecord.value = true
}

const openedContent = computed(() => {
  const { success: done, details } = opened.value
  const content = done && !details.changes && !details.files ? summarize(opened.value) : '—'
  return content === '—' ? null : content
})

// The exams of a batch download or of a deleted course
const openedArchives = computed(() =>
  opened.value.target_type === 'course' ? opened.value.details.archives?.join('、') : null
)

const isAboutExam = (record) => record.target_type === 'archive' && record.target_id !== null

const targetHref = (record) =>
  record.target_type === 'archive'
    ? sharedArchiveLink(record.target_now.course_id, record.target_id)
    : '/admin'

function openTarget(record) {
  if (record.target_type === 'archive') {
    router.push({
      path: '/archive',
      query: { course: record.target_now.course_id, archive: record.target_id },
    })
  } else {
    find(record.target_type, record.target_now.name)
  }
}

function find(type, name) {
  showRecord.value = false
  emit('find', type, name)
}

const showOnlyExam = (record) =>
  showOnly({ target: { id: record.target_id, name: record.target_name } })

const showOnlyUser = (record) =>
  showOnly({ user: { id: record.user_id, name: record.user_name ?? '' } })
</script>

<style scoped>
.log-filters {
  display: grid;
  grid-template-columns: 1.3fr 1.3fr 1fr 0.8fr 0.8fr;
  gap: 1rem;
  max-width: 68rem;
}

.log-filters > * {
  min-width: 0;
}

.custom-range {
  grid-column: 4 / -1;
}

.relative {
  position: relative;
}

.search-icon {
  position: absolute;
  left: 1rem;
  top: 50%;
  margin-top: -0.5rem;
}

:deep(.p-datatable-tbody > tr) {
  cursor: pointer;
}

.log-time {
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  cursor: pointer;
}

.log-link {
  color: var(--p-primary-color);
}

/* An unusually long text must not push the columns after it far away */
.log-summary {
  max-width: 24rem;
  overflow: hidden;
  text-overflow: ellipsis;
}

.log-details {
  display: grid;
  grid-template-columns: 6rem 1fr;
  gap: 1rem;
  margin: 0;
}

.log-details dt {
  color: var(--text-secondary);
}

.log-details dd {
  margin: 0;
  overflow-wrap: anywhere;
}

:deep(.log-value) {
  overflow-wrap: anywhere;
  white-space: pre-line;
}

.scan-failed {
  color: var(--p-red-400);
}

@media (max-width: 767px) {
  .log-filters {
    grid-template-columns: 1fr 1fr;
    gap: 0.75rem;
  }

  .log-filters > :nth-child(3),
  .custom-range {
    grid-column: 1 / -1;
  }

  :deep(.p-datatable-header-cell),
  :deep(.p-datatable-tbody > tr > td) {
    padding-left: 0.5rem;
    padding-right: 0.5rem;
  }
}
</style>
