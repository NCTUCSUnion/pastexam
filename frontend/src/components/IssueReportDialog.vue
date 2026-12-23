<template>
  <Dialog
    v-model:visible="visible"
    :modal="true"
    :draggable="false"
    :closeOnEscape="true"
    :style="{ width: '36rem', maxWidth: '90vw' }"
    :contentStyle="{ display: 'flex', flexDirection: 'column', overflow: 'hidden' }"
    :pt="{ root: { 'aria-label': '問題回報', 'aria-labelledby': null } }"
  >
    <template #header>
      <div class="flex align-items-center gap-2.5">
        <i class="pi pi-comments text-2xl" />
        <div class="text-xl leading-tight font-semibold">問題回報</div>
      </div>
    </template>
    <Tabs v-model:value="tab">
      <TabList>
        <Tab value="new">新增回報</Tab>
        <Tab value="mine">我的回報</Tab>
      </TabList>
    </Tabs>
    <!-- Only this part scrolls; tabs and buttons stay in view -->
    <div class="report-body" :class="{ 'is-list': tab === 'mine' }">
      <MyReports v-if="tab === 'mine'" :key="openCount" />
      <template v-else>
        <div class="field">
          <label for="issue-type" class="font-semibold">問題類型</label>
          <Select
            id="issue-type"
            v-model="form.type"
            :options="ISSUE_TYPES"
            optionLabel="label"
            optionValue="value"
            placeholder="選擇問題類型"
            class="w-full mt-2"
          />
        </div>

        <template v-if="form.type === MISSING_ARCHIVE">
          <div class="field mt-3">
            <label for="missing-course" class="font-semibold">課程名稱</label>
            <InputText
              id="missing-course"
              v-model="form.course"
              placeholder="例如：作業系統"
              class="w-full mt-2"
              :maxlength="50"
            />
          </div>
          <div class="field mt-3">
            <label for="missing-professor" class="font-semibold">授課教授</label>
            <InputText
              id="missing-professor"
              v-model="form.professor"
              placeholder="例如：王小明"
              class="w-full mt-2"
              :maxlength="50"
            />
          </div>
          <div class="grid grid-cols-1 md:grid-cols-2 gap-3 mt-3">
            <div class="field">
              <label for="missing-year" class="font-semibold">年份 (選填)</label>
              <InputText
                id="missing-year"
                v-model="form.year"
                placeholder="例如：2024"
                class="w-full mt-2"
                :maxlength="20"
              />
            </div>
            <div class="field">
              <label for="missing-type" class="font-semibold">考試類型 (選填)</label>
              <Select
                id="missing-type"
                v-model="form.examType"
                :options="ARCHIVE_TYPE_OPTIONS"
                optionLabel="name"
                optionValue="value"
                placeholder="選擇考試類型"
                class="w-full mt-2"
              />
            </div>
          </div>
          <div class="field mt-3">
            <label for="missing-notes" class="font-semibold">補充說明 (選填)</label>
            <Textarea
              id="missing-notes"
              v-model="form.description"
              placeholder="例如：舊版系統有這份，新版找不到"
              class="w-full mt-2"
              rows="3"
              :maxlength="2000"
            />
          </div>
        </template>
        <template v-else>
          <div class="field mt-3">
            <label for="issue-title" class="font-semibold">問題標題</label>
            <InputText
              id="issue-title"
              v-model="form.title"
              placeholder="簡短描述遇到的問題"
              class="w-full mt-2"
              :maxlength="100"
            />
            <small class="text-gray-500">{{ form.title.length }}/100</small>
          </div>

          <div class="field mt-3">
            <label for="issue-description" class="font-semibold">詳細描述</label>
            <Textarea
              id="issue-description"
              v-model="form.description"
              placeholder="請詳細描述遇到的問題，包括：&#10;1. 操作步驟&#10;2. 預期結果&#10;3. 實際結果"
              class="w-full mt-2"
              rows="8"
              :maxlength="2000"
            />
            <small class="text-gray-500">{{ form.description.length }}/2000</small>
          </div>
        </template>
      </template>
    </div>

    <template #footer>
      <small v-if="tab === 'mine'" class="mr-auto" style="color: var(--text-secondary)">
        已處理的回報僅顯示近 180 天內的資料
      </small>
      <template v-else>
        <Button label="取消" severity="secondary" @click="visible = false" />
        <Button
          label="送出"
          icon="pi pi-send"
          :loading="sending"
          :disabled="!canSend"
          @click="send"
        />
      </template>
    </template>
  </Dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useToast } from 'primevue/usetoast'
import { reportService } from '../api'
import { ARCHIVE_TYPE_OPTIONS } from '../constants/archive'
import { MISSING_ARCHIVE, SITE_ISSUE, SITE_ISSUE_KINDS } from '../constants/report'
import { trackEvent, EVENTS } from '../utils/analytics'
import { getIssueContext } from '../utils/issueContext'
import { notifyError } from '../utils/notifyError'
import { describeReportError } from '../utils/reportError'
import MyReports from './MyReports.vue'

const visible = defineModel('visible', { type: Boolean, default: false })

// 'new' or 'mine'
const tab = defineModel('tab', { type: String, default: 'new' })

defineProps({
  // Grows each time the dialog is asked for, also while it is open: the reports load again
  openCount: { type: Number, default: 0 },
})

const ISSUE_TYPES = [{ label: '考古題缺失', value: MISSING_ARCHIVE }, ...SITE_ISSUE_KINDS]

const route = useRoute()
const toast = useToast()

// Of a missing exam, course to examType are filled in instead of the title
const emptyForm = () => ({
  type: '',
  title: '',
  description: '',
  course: '',
  professor: '',
  year: '',
  examType: null,
})

const form = ref(emptyForm())
const sending = ref(false)
// The page the user is on, taken when the dialog opens
let page = ''

function describePage() {
  const { course, preview } = getIssueContext() ?? {}
  return [route?.fullPath, course?.name, preview?.open && preview.name]
    .filter(Boolean)
    .join(' · ')
    .slice(0, 300)
}

watch(
  visible,
  (open) => {
    if (!open) return
    form.value = emptyForm()
    page = describePage()
  },
  { immediate: true }
)

const canSend = computed(() => {
  const { type, title, description, course, professor } = form.value
  if (type === MISSING_ARCHIVE) return Boolean(course.trim() && professor.trim())
  return Boolean(type && title.trim() && description.trim())
})

function buildReport() {
  const { type, title, description, course, professor, year, examType } = form.value
  if (type === MISSING_ARCHIVE) {
    return { type, course, professor, year, archive_type: examType, description }
  }
  return { type: SITE_ISSUE, reason: type, title, description, page }
}

async function send() {
  sending.value = true
  try {
    await reportService.createReport(buildReport())
    trackEvent(EVENTS.SUBMIT_ISSUE_REPORT, { type: form.value.type })
    form.value = emptyForm()
    // Shows the new report on top
    tab.value = 'mine'
    toast.add({ severity: 'success', summary: '回報已送出', life: 3000 })
  } catch (error) {
    notifyError(toast, error, {
      log: 'Report error:',
      summary: '回報失敗',
      detail: describeReportError(error),
    })
  } finally {
    sending.value = false
  }
}
</script>

<style scoped>
.report-body {
  flex: 1 1 auto;
  min-height: 0;
  padding-top: 1rem;
  overflow-y: auto;
}

/* The same height however many reports there are */
.report-body.is-list {
  height: min(23rem, 52vh);
  padding-top: 0;
}

:deep(.p-inputtext) {
  width: 100%;
}
</style>
