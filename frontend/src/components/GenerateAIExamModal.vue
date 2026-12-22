<template>
  <div>
    <Dialog
      :visible="visible"
      @update:visible="$emit('update:visible', $event)"
      :modal="true"
      :draggable="false"
      :style="{ width: '900px', maxWidth: '95vw' }"
      :autoFocus="false"
      :pt="{ root: { 'aria-label': 'AI 模擬試題', 'aria-labelledby': null } }"
    >
      <template #header>
        <div class="flex align-items-center gap-2.5">
          <i class="pi pi-sparkles text-2xl" />
          <div class="flex flex-column">
            <div class="text-xl leading-tight font-semibold">AI 模擬試題</div>
            <div
              v-if="headerMetaItems.length"
              class="text-sm mt-1 flex flex-wrap gap-3"
              style="color: var(--text-secondary)"
            >
              <span v-for="item in headerMetaItems" :key="item.key" class="flex align-items-center">
                <i :class="`pi ${item.icon} mr-1`"></i>
                {{ item.value }}
              </span>
            </div>
          </div>
        </div>
      </template>

      <div
        v-if="currentStep === 'loading'"
        class="flex flex-column align-items-center justify-content-center p-6"
      >
        <ProgressSpinner class="app-progress-spinner" :strokeWidth="8" aria-label="載入中" />
        <p class="mt-4 text-lg font-semibold">載入中...</p>
      </div>

      <div v-else-if="currentStep === 'selectProfessor'" class="flex flex-column gap-4">
        <div class="flex flex-column gap-2">
          <label class="font-semibold">課程分類</label>
          <Select
            v-model="form.category"
            :options="categoryOptions"
            optionLabel="name"
            optionValue="value"
            placeholder="選擇課程分類"
            class="w-full"
            @change="onCategoryChange"
          />
        </div>

        <div class="flex flex-column gap-2">
          <label class="font-semibold">課程名稱</label>
          <Select
            v-model="form.course_name"
            :options="availableCourses"
            optionLabel="name"
            optionValue="name"
            placeholder="選擇課程"
            class="w-full"
            :disabled="!form.category"
            filter
            @change="onCourseChange"
          />
        </div>

        <div class="flex flex-column gap-2">
          <label class="font-semibold">教授</label>
          <Select
            v-model="form.professor"
            :options="availableProfessors"
            placeholder="選擇教授"
            class="w-full"
            :disabled="!form.course_name"
            filter
            @change="onProfessorChange"
          />
        </div>
      </div>

      <!-- Step 2: Select past exams -->
      <div v-else-if="currentStep === 'selectArchives'" class="flex flex-column gap-3">
        <!-- Type filter -->
        <div class="field">
          <label for="archiveTypeFilter" class="block mb-2 font-semibold">考古題類型</label>
          <Select
            id="archiveTypeFilter"
            v-model="archiveTypeFilter"
            :options="archiveTypeOptions"
            optionLabel="name"
            optionValue="value"
            placeholder="選擇類型"
            class="w-full"
            showClear
          />
        </div>

        <div class="text-sm text-500">
          找到 {{ matchingArchivesCount }} 份考古題
          <span v-if="pinnedSelectedArchivesCount > 0">
            （已選擇但不符合篩選：{{ pinnedSelectedArchivesCount }}）
          </span>
        </div>

        <div v-if="filteredArchives.length === 0" class="p-4 text-center text-500">
          <i class="pi pi-inbox text-4xl mb-3"></i>
          <div>找不到該教授的期中考或期末考</div>
        </div>

        <div v-else class="flex flex-column gap-2" style="max-height: 30vh; overflow-y: auto">
          <div
            v-for="archive in filteredArchives"
            :key="archive.id"
            class="p-3 border-round surface-50"
            :class="{
              'surface-200': selectedArchiveIds.includes(archive.id),
              'opacity-50': isArchiveDisabled(archive.id),
            }"
          >
            <div class="flex align-items-center gap-3">
              <Checkbox
                :modelValue="selectedArchiveIds.includes(archive.id)"
                :binary="true"
                :disabled="isArchiveDisabled(archive.id)"
                @change="toggleArchiveSelection(archive.id)"
              />
              <div
                class="flex-1 cursor-pointer"
                @click="!isArchiveDisabled(archive.id) && toggleArchiveSelection(archive.id)"
              >
                <div class="font-semibold">{{ archive.name }}</div>
                <div class="text-sm text-500 mt-1">
                  <span class="mr-3">
                    <i class="pi pi-calendar mr-1"></i>
                    {{ archive.academic_year }}
                  </span>
                  <span>
                    <i class="pi pi-bookmark mr-1"></i>
                    {{ getArchiveTypeName(archive.archive_type) }}
                  </span>
                </div>
              </div>
              <Button
                icon="pi pi-eye"
                label="預覽"
                size="small"
                severity="secondary"
                @click.stop="previewArchive(archive)"
              />
            </div>
          </div>
        </div>

        <div class="flex flex-column gap-2">
          <small class="text-sm text-500">
            建議選擇 2-3 份考古題以獲得最佳生成效果（已選擇 {{ selectedArchiveIds.length }}/3）
          </small>
        </div>
      </div>

      <div
        v-else-if="currentStep === 'generating'"
        class="flex flex-column align-items-center justify-content-center p-6"
      >
        <ProgressSpinner class="app-progress-spinner" :strokeWidth="8" aria-label="生成中" />
        <p class="mt-4 text-lg font-semibold">正在分析考古題並生成模擬試題</p>
        <p class="text-sm text-500 mt-2">這可能需要 2-5 分鐘，您可以關閉視窗稍後再回來查看結果</p>
        <div
          v-if="taskStatusLabel"
          class="mt-4 flex align-items-center gap-2 text-sm"
          style="color: var(--text-secondary)"
        >
          <i :class="`pi ${taskStatusIcon}`" />
          <span>{{ taskStatusLabel }}</span>
        </div>
      </div>

      <div
        v-else-if="currentStep === 'error'"
        class="flex flex-column align-items-center justify-content-center p-6"
      >
        <i class="pi pi-exclamation-triangle text-6xl text-red-500 mb-4"></i>
        <p class="text-lg font-semibold text-red-600 mb-2">
          {{ currentTaskId ? '連線中斷' : '生成失敗' }}
        </p>
        <p class="text-500">{{ errorMessage }}</p>
      </div>

      <!-- Result step -->
      <div
        v-else-if="currentStep === 'result'"
        class="flex flex-column gap-3"
        style="height: 70vh; overflow: hidden"
      >
        <div class="p-3 surface-100 border-round">
          <div class="text-sm text-500 mb-2">使用的考古題</div>
          <div v-for="(archive, index) in result.archives_used" :key="index" class="text-sm mb-1">
            <i class="pi pi-file-pdf text-red-500 mr-2"></i>
            <span class="font-semibold">{{ archive.academic_year }}</span> -
            {{ archive.name }}
          </div>
        </div>

        <Divider />

        <div class="flex flex-column flex-1" style="min-height: 0">
          <div class="flex justify-content-between align-items-center mb-3">
            <div class="text-lg font-semibold">生成的模擬試題</div>
            <Button
              icon="pi pi-copy"
              label="複製"
              size="small"
              severity="secondary"
              @click="copyContent"
            />
          </div>
          <div
            class="exam-content p-3 surface-50 border-round flex-1"
            style="line-height: 1.8; overflow-y: auto"
            v-html="renderedExam"
          ></div>
        </div>
      </div>

      <!-- Footer actions -->

      <template #footer>
        <div class="flex items-center gap-2 w-full">
          <Button
            icon="pi pi-cog"
            label="API Key 設定"
            severity="secondary"
            @click="openApiKeyModal"
          />

          <div class="flex gap-2 ml-auto">
            <Button
              v-if="currentStep === 'selectArchives'"
              label="上一步"
              icon="pi pi-arrow-left"
              severity="secondary"
              @click="goBackToProfessorSelection"
            />
            <Button
              v-if="currentStep === 'selectProfessor'"
              label="下一步"
              icon="pi pi-arrow-right"
              severity="success"
              @click="goToArchiveSelection"
              :disabled="!canGoToNextStep"
            />
            <Button
              v-else-if="currentStep === 'selectArchives'"
              label="開始生成"
              icon="pi pi-sparkles"
              severity="info"
              @click="generateExam"
              :disabled="selectedArchiveIds.length === 0"
            />
            <Button
              v-else-if="currentStep === 'result'"
              label="重新生成"
              icon="pi pi-refresh"
              severity="secondary"
              @click="confirmRegenerate"
            />
            <Button
              v-if="currentStep === 'result'"
              label="下載 PDF"
              icon="pi pi-file-pdf"
              severity="success"
              @click="downloadResult"
            />
            <Button
              v-if="currentStep === 'error' && currentTaskId"
              label="重新連線"
              icon="pi pi-replay"
              severity="secondary"
              @click="resumeTask(currentTaskId)"
            />
            <Button
              v-else-if="currentStep === 'error'"
              label="重試"
              icon="pi pi-refresh"
              severity="warning"
              @click="resetToSelect"
            />
          </div>
        </div>
      </template>
    </Dialog>

    <!-- API key settings modal -->
    <Dialog
      :visible="showApiKeyModal"
      @update:visible="handleApiKeyModalClose"
      :modal="true"
      :style="{ width: '500px' }"
      :draggable="false"
      :closable="true"
      :pt="{ root: { 'aria-label': 'API Key 設定', 'aria-labelledby': null } }"
    >
      <template #header>
        <div class="flex align-items-center gap-2.5">
          <i class="pi pi-cog text-2xl" />
          <div class="text-xl leading-tight font-semibold">API Key 設定</div>
        </div>
      </template>
      <div class="flex flex-column gap-4">
        <div class="text-sm text-500">請設定您的 Google Gemini API Key 以使用 AI 模擬試題功能</div>

        <div class="flex flex-column gap-2">
          <label class="font-semibold">API Key 狀態</label>
          <div v-if="apiKeyStatus.has_api_key" class="p-3 bg-green-50 border-round">
            <div class="flex align-items-center gap-2">
              <i class="pi pi-check-circle text-green-600"></i>
              <span class="text-green-700">已設定：{{ apiKeyStatus.api_key_masked }}</span>
            </div>
          </div>
          <div v-else class="p-3 bg-orange-50 border-round">
            <div class="flex align-items-center gap-2">
              <i class="pi pi-exclamation-triangle text-orange-600"></i>
              <span class="text-orange-700">尚未設定 API Key</span>
            </div>
          </div>
        </div>

        <div v-if="!apiKeyStatus.has_api_key" class="flex flex-column gap-2">
          <label class="font-semibold">Google Gemini API Key</label>
          <Password
            v-model="apiKeyForm.key"
            placeholder="輸入 Gemini API Key"
            class="w-full"
            inputClass="w-full"
            toggleMask
            :feedback="false"
          />
          <small class="text-500">
            您可以在
            <a href="https://aistudio.google.com/app/apikey" target="_blank" class="text-blue-300"
              >Google AI Studio</a
            >
            獲取免費的 API Key
          </small>
        </div>
      </div>

      <template #footer>
        <div class="flex justify-content-end gap-2">
          <Button
            v-if="apiKeyStatus.has_api_key"
            label="移除"
            icon="pi pi-trash"
            severity="danger"
            @click="clearApiKey"
            :loading="apiKeyLoading"
          />
          <Button
            v-if="!apiKeyStatus.has_api_key"
            label="儲存"
            icon="pi pi-check"
            severity="success"
            @click="saveApiKey"
            :loading="apiKeyLoading"
            :disabled="!apiKeyForm.key.trim()"
          />
        </div>
      </template>
    </Dialog>

    <PdfPreviewModal
      v-if="showArchivePreview"
      :visible="showArchivePreview"
      @update:visible="showArchivePreview = $event"
      :courseId="selectedCourseId"
      :archiveId="archivePreviewMeta.archiveId"
      :showDiscussion="false"
      :previewUrl="archivePreviewUrl"
      :title="archivePreviewMeta.title"
      :academicYear="archivePreviewMeta.academicYear"
      :archiveType="archivePreviewMeta.archiveType"
      :courseName="archivePreviewMeta.courseName"
      :professorName="archivePreviewMeta.professorName"
      :loading="archivePreviewLoading"
      :error="archivePreviewError"
      @hide="closeArchivePreview"
      @error="handleArchivePreviewError"
      @download="downloadArchiveFromPreview"
    />
  </div>
</template>

<script setup>
import {
  ref,
  shallowRef,
  computed,
  watch,
  inject,
  onMounted,
  onBeforeUnmount,
  defineAsyncComponent,
} from 'vue'
import { aiExamService, courseService, archiveService } from '../api'
import { trackEvent, EVENTS } from '../utils/analytics'
import { useUnauthorizedEvent } from '../utils/useUnauthorizedEvent'
import { isUnauthorizedError } from '../utils/http'
import { STORAGE_KEYS, getLocalJson, setLocalJson, removeLocalItem } from '../utils/storage'
import { getCurrentUser } from '../utils/auth'
import { archiveFileName, saveBytes, startDownload } from '../utils/download'

const PdfPreviewModal = defineAsyncComponent(() => import('./PdfPreviewModal.vue'))

const props = defineProps({
  visible: Boolean,
  coursesList: Object,
})

const emit = defineEmits(['update:visible'])

const toast = inject('toast')
const confirm = inject('confirm')

const currentStep = ref('loading')
const errorMessage = ref('')
const result = ref(null)
const availableArchives = ref([])
const selectedArchiveIds = ref([])
const currentTaskId = ref(null)
const taskStatus = ref('')

const showApiKeyModal = ref(false)
const apiKeyStatus = ref({ has_api_key: false, api_key_masked: null })
const apiKeyForm = ref({ key: '' })
const apiKeyLoading = ref(false)

const TASK_STORAGE_KEY = STORAGE_KEYS.local.AI_EXAM_CURRENT_TASK

const form = ref({
  category: null,
  course_name: null,
  professor: null,
})

const categoryOptions = [
  { name: '大一課程', value: 'freshman' },
  { name: '大二課程', value: 'sophomore' },
  { name: '大三課程', value: 'junior' },
  { name: '大四課程', value: 'senior' },
  { name: '研究所課程', value: 'graduate' },
  { name: '跨領域課程', value: 'interdisciplinary' },
  { name: '通識課程', value: 'general' },
]

const headerMetaItems = computed(() => {
  const courseName = (form.value.course_name || '').trim()
  const professorName = (form.value.professor || '').trim()

  return [
    courseName ? { key: 'course', icon: 'pi-book', value: courseName } : null,
    professorName ? { key: 'professor', icon: 'pi-user', value: professorName } : null,
  ].filter(Boolean)
})

const archiveTypeMap = {
  midterm: '期中考',
  final: '期末考',
  quiz: '小考',
  other: '其他',
}

const getArchiveTypeName = (type) => {
  return archiveTypeMap[type] || type
}

const availableCourses = computed(() => {
  if (!form.value.category || !props.coursesList) return []
  return props.coursesList[form.value.category] || []
})

const availableProfessors = ref([])
const archiveTypeFilter = ref(null)

const archiveTypeOptions = [
  { name: '期中考', value: 'midterm' },
  { name: '期末考', value: 'final' },
]

const selectedCourseId = ref(null)

const baseArchives = computed(() => {
  return availableArchives.value.filter(
    (archive) => archive.archive_type === 'midterm' || archive.archive_type === 'final'
  )
})

const matchingArchivesCount = computed(() => {
  if (!archiveTypeFilter.value) return baseArchives.value.length
  return baseArchives.value.filter((archive) => archive.archive_type === archiveTypeFilter.value)
    .length
})

const pinnedSelectedArchivesCount = computed(() => {
  if (!archiveTypeFilter.value) return 0
  return baseArchives.value.filter(
    (archive) =>
      selectedArchiveIds.value.includes(archive.id) &&
      archive.archive_type !== archiveTypeFilter.value
  ).length
})

const filteredArchives = computed(() => {
  const archives = baseArchives.value
  if (!archiveTypeFilter.value) return archives

  const pinnedSelected = archives.filter(
    (archive) =>
      selectedArchiveIds.value.includes(archive.id) &&
      archive.archive_type !== archiveTypeFilter.value
  )
  const matching = archives.filter((archive) => archive.archive_type === archiveTypeFilter.value)

  const pinnedSelectedIds = new Set(pinnedSelected.map((a) => a.id))
  return [...pinnedSelected, ...matching.filter((a) => !pinnedSelectedIds.has(a.id))]
})

const canGoToNextStep = computed(() => {
  return form.value.category && form.value.course_name && form.value.professor
})

const MAX_ARCHIVES = 3

const isArchiveDisabled = (archiveId) => {
  return (
    selectedArchiveIds.value.length >= MAX_ARCHIVES && !selectedArchiveIds.value.includes(archiveId)
  )
}

const toggleArchiveSelection = (archiveId) => {
  if (isArchiveDisabled(archiveId)) {
    return
  }

  const index = selectedArchiveIds.value.indexOf(archiveId)
  if (index > -1) {
    selectedArchiveIds.value.splice(index, 1)
  } else {
    selectedArchiveIds.value.push(archiveId)
  }
}

// Archives of the chosen course: fetched for the professor list, reused for the next step
let courseArchivesCache = null
// Only the answer for the latest course choice may fill the professor list
let courseRequestSeq = 0

const onCategoryChange = () => {
  courseRequestSeq++
  courseArchivesCache = null
  form.value.course_name = null
  form.value.professor = null
  selectedCourseId.value = null
  availableProfessors.value = []
  availableArchives.value = []
  selectedArchiveIds.value = []
}

const onCourseChange = async () => {
  const requestSeq = ++courseRequestSeq
  form.value.professor = null
  availableArchives.value = []
  selectedArchiveIds.value = []
  selectedCourseId.value = null
  courseArchivesCache = null

  if (!form.value.course_name) {
    availableProfessors.value = []
    return
  }

  try {
    const course = availableCourses.value.find((c) => c.name === form.value.course_name)
    if (!course) return
    selectedCourseId.value = course.id

    const { data } = await courseService.getCourseArchives(course.id)
    if (requestSeq !== courseRequestSeq) return
    courseArchivesCache = { courseId: course.id, data }

    const professorsSet = new Set()
    data.forEach((archive) => {
      if (archive.professor) {
        professorsSet.add(archive.professor)
      }
    })

    availableProfessors.value = Array.from(professorsSet).sort()
  } catch (error) {
    if (requestSeq !== courseRequestSeq) return
    console.error('Error fetching professors:', error)
    if (isUnauthorizedError(error)) {
      return
    }
    toast.add({
      severity: 'error',
      summary: '載入失敗',
      detail: '無法載入教授清單',
      life: 3000,
    })
  }
}

const onProfessorChange = () => {
  availableArchives.value = []
  selectedArchiveIds.value = []
}

const goToArchiveSelection = async () => {
  if (!canGoToNextStep.value) return

  try {
    const course = availableCourses.value.find((c) => c.name === form.value.course_name)
    if (!course) return
    selectedCourseId.value = course.id

    const data =
      courseArchivesCache?.courseId === course.id
        ? courseArchivesCache.data
        : (await courseService.getCourseArchives(course.id)).data

    availableArchives.value = data
      .filter((archive) => archive.professor === form.value.professor)
      .sort((a, b) => b.academic_year - a.academic_year)

    if (availableArchives.value.length === 0) {
      toast.add({
        severity: 'warning',
        summary: '找不到考古題',
        detail: '該教授沒有考古題',
        life: 3000,
      })
      return
    }

    const hasValidArchives = availableArchives.value.some(
      (archive) => archive.archive_type === 'midterm' || archive.archive_type === 'final'
    )

    if (!hasValidArchives) {
      toast.add({
        severity: 'error',
        summary: '找不到考古題',
        detail: '該教授沒有期中考或期末考',
        life: 3000,
      })
      return
    }

    currentStep.value = 'selectArchives'
  } catch (error) {
    console.error('Error fetching archives:', error)
    if (isUnauthorizedError(error)) {
      return
    }
    toast.add({
      severity: 'error',
      summary: '載入失敗',
      detail: '服務暫時無法使用，請稍後再試',
      life: 3000,
    })
  }
}

const goBackToProfessorSelection = () => {
  currentStep.value = 'selectProfessor'
  selectedArchiveIds.value = []
  archiveTypeFilter.value = null
}

const showArchivePreview = ref(false)
const archivePreviewUrl = ref('')
const archivePreviewLoading = ref(false)
const archivePreviewError = ref(false)
const archivePreviewMeta = ref({
  title: '',
  academicYear: null,
  archiveType: '',
  courseName: '',
  professorName: '',
  archiveId: null,
})

const previewArchive = async (archive) => {
  const courseId = selectedCourseId.value
  if (!courseId) {
    toast.add({
      severity: 'error',
      summary: '預覽失敗',
      detail: '無法取得課程資訊，請重新選擇課程後再試',
      life: 3000,
    })
    return
  }

  archivePreviewMeta.value = {
    title: archive?.name || '考古題預覽',
    academicYear: archive?.academic_year ?? null,
    archiveType: archive?.archive_type || '',
    courseName: form.value.course_name || '',
    professorName: form.value.professor || '',
    archiveId: archive?.id ?? null,
  }

  showArchivePreview.value = true
  archivePreviewLoading.value = true
  archivePreviewError.value = false
  archivePreviewUrl.value = ''

  try {
    const { data } = await archiveService.getArchivePreviewUrl(courseId, archive.id)
    archivePreviewUrl.value = data?.url || ''

    trackEvent(EVENTS.PREVIEW_ARCHIVE, {
      context: 'ai-exam-modal',
      courseName: form.value.course_name || '',
      professor: form.value.professor || '',
      archiveId: archive.id,
      archiveType: archive.archive_type,
      academicYear: archive.academic_year,
    })
  } catch (error) {
    console.error('Preview error:', error)
    if (isUnauthorizedError(error)) {
      return
    }
    archivePreviewError.value = true
    toast.add({
      severity: 'error',
      summary: '預覽失敗',
      detail: '無法載入預覽，請稍後再試',
      life: 3000,
    })
  } finally {
    archivePreviewLoading.value = false
  }
}

const handleArchivePreviewError = () => {
  archivePreviewError.value = true
}

const closeArchivePreview = () => {
  showArchivePreview.value = false
  archivePreviewLoading.value = false
  archivePreviewError.value = false
  archivePreviewUrl.value = ''
  archivePreviewMeta.value = {
    title: '',
    academicYear: null,
    archiveType: '',
    courseName: '',
    professorName: '',
    archiveId: null,
  }
}

const downloadArchiveFromPreview = async (done, getPdfBytes) => {
  const finish = typeof done === 'function' ? done : () => {}
  const courseId = selectedCourseId.value
  const meta = { ...archivePreviewMeta.value }

  if (!courseId || !meta.archiveId) {
    finish()
    return
  }

  try {
    // The preview already holds the PDF: save it instead of downloading it again
    const bytes = getPdfBytes ? await getPdfBytes().catch(() => null) : null
    if (bytes) {
      saveBytes(
        bytes,
        archiveFileName({
          year: meta.academicYear,
          courseName: meta.courseName,
          professor: meta.professorName,
          name: meta.title,
        })
      )
      // Asking for the link is what counts a download
      archiveService
        .getArchiveDownloadUrl(courseId, meta.archiveId)
        .catch((error) => console.error('Failed to count the download:', error))
      return
    }

    const { data } = await archiveService.getArchiveDownloadUrl(courseId, meta.archiveId)
    const url = data?.url
    if (!url) throw new Error('Missing download url')
    // The link makes the browser save the file
    startDownload(url)
  } catch (error) {
    console.error('Download error:', error)
    if (!isUnauthorizedError(error)) {
      toast.add({
        severity: 'error',
        summary: '下載失敗',
        detail: '無法下載檔案，請稍後再試',
        life: 3000,
      })
    }
  } finally {
    finish()
  }
}

let taskWebSocket = null
let closeResetTimeoutId = null

// Generation takes minutes, so a dropped connection (sleep, network switch, deploy)
// is retried instead of forgetting a task that is still running on the server
const MAX_RECONNECT_ATTEMPTS = 5
let reconnectAttempts = 0
let reconnectTimer = null

const cancelReconnect = () => {
  if (reconnectTimer) {
    clearTimeout(reconnectTimer)
    reconnectTimer = null
  }
}

// Bumped by closing (and so by every new attempt): a socket whose ticket arrives
// after that is not used
let taskSocketSeq = 0

const closeTaskWebSocket = () => {
  taskSocketSeq += 1
  cancelReconnect()
  if (!taskWebSocket) return
  try {
    // Mark as intentional close so onclose/onerror won't flip UI to error.
    taskWebSocket.__manualClose = true
    taskWebSocket.close()
  } catch {
    // ignore
  }
  taskWebSocket = null
}

// Error codes sent by the backend for failed or missing tasks
const TASK_ERROR_MESSAGES = {
  api_key_missing: '尚未設定 Gemini API Key，請先設定後再生成。',
  api_key_invalid: 'Gemini API Key 無效或已失效，請更新 API Key 後再試。',
  quota_exceeded: 'Gemini API 用量已達上限，請稍後再試或改用其他 API Key。',
  timeout: '生成時間過長已逾時，請減少選取的考古題後再試。',
  interrupted: '生成被中斷（可能逾時或系統正在更新），請重新生成。',
  empty_response: 'AI 沒有產生內容，請稍後再試。',
  expired: '找不到這個生成任務（結果只保留 24 小時），請重新生成。',
}
const DEFAULT_TASK_ERROR = '生成失敗，請稍後再試'

const handleTaskStatusData = (statusData, context = {}) => {
  if (statusData.status === 'complete') {
    if (statusData.result && statusData.result.generated_content) {
      result.value = statusData.result
      // A followed task (409) has no stored course; take it from the archives used
      const usedArchive = statusData.result.archives_used?.[0]
      if (!form.value.course_name && usedArchive) {
        form.value.course_name = usedArchive.course
        form.value.professor = usedArchive.professor
      }
      currentStep.value = 'result'

      const taskId = statusData.task_id
      if (!hasShownSuccessToastForTask(taskId)) {
        toast.add({
          severity: 'success',
          summary: '生成成功',
          detail: '模擬試題已成功生成',
          life: 3000,
        })

        trackEvent(EVENTS.GENERATE_AI_EXAM, {
          category: context.category || form.value.category || 'unknown',
          courseName: context.courseName || form.value.course_name || 'unknown',
          professor: context.professor || form.value.professor || 'unknown',
          archivesUsed: statusData.result.archives_used?.length || 0,
        })

        updateTaskInStorage(taskId, { successToastShown: true })
      }
    } else {
      // The task is over; the heading must say failed, not a lost connection
      currentTaskId.value = null
      errorMessage.value = '生成失敗，請稍後再試'
      currentStep.value = 'error'

      toast.add({
        severity: 'error',
        summary: '生成失敗',
        detail: errorMessage.value,
        life: 3000,
      })
    }
    return true
  }

  if (statusData.status === 'failed' || statusData.status === 'not_found') {
    clearTaskFromStorage()
    currentTaskId.value = null
    result.value = null
    errorMessage.value =
      TASK_ERROR_MESSAGES[statusData.error] ??
      (statusData.status === 'not_found' ? TASK_ERROR_MESSAGES.expired : DEFAULT_TASK_ERROR)
    currentStep.value = 'error'

    toast.add({
      severity: 'error',
      summary: '生成失敗',
      detail: errorMessage.value,
      life: 5000,
    })
    return true
  }

  return false
}

// Retries a lost connection a few times, then tells the user how to pick it up
const retryTaskConnection = (taskId, context) => {
  if (reconnectAttempts < MAX_RECONNECT_ATTEMPTS) {
    const delay = Math.min(1000 * 2 ** reconnectAttempts, 15000)
    reconnectAttempts += 1
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null
      if (currentStep.value !== 'generating' || currentTaskId.value !== taskId) return
      // A reconnect asks for a new ticket: each one opens a single socket
      startTaskWebSocketStream(taskId, context)
    }, delay)
    return
  }

  // Keep the saved task: it may still finish, and 重新連線 can pick it up later
  taskStatus.value = ''
  errorMessage.value = '與伺服器的連線中斷，生成可能仍在背景進行。請稍後按「重新連線」查看結果。'
  currentStep.value = 'error'
  toast.add({
    severity: 'warn',
    summary: '連線中斷',
    detail: errorMessage.value,
    life: 5000,
  })
}

// Resolves to false only when no socket can be made at all
const startTaskWebSocketStream = async (taskId, context = {}) => {
  closeTaskWebSocket()
  const attempt = taskSocketSeq

  let finished = false
  let socket
  try {
    // Asks for a ticket first unless the submit response brought one
    socket = await aiExamService.openTaskStatusWebSocket(taskId)
  } catch (e) {
    console.error('Failed to open the task status socket:', e)
    // Closed or restarted meanwhile, or logged out (the API client handles that)
    if (attempt !== taskSocketSeq || isUnauthorizedError(e)) return true
    if (currentStep.value === 'generating') retryTaskConnection(taskId, context)
    return true
  }
  if (attempt !== taskSocketSeq) {
    if (socket) {
      socket.__manualClose = true
      socket.close()
    }
    return true
  }
  if (!socket) return false
  taskWebSocket = socket

  socket.onopen = () => {
    taskStatus.value = 'pending'
  }

  socket.onmessage = (event) => {
    try {
      const statusData = JSON.parse(event.data)
      if (!statusData || typeof statusData !== 'object') {
        throw new Error('Invalid status payload: not an object')
      }
      if (!statusData.task_id) {
        throw new Error('Invalid status payload: missing task_id')
      }
      if (statusData.task_id !== taskId) {
        throw new Error(
          `Invalid status payload: task_id mismatch (expected ${taskId}, got ${statusData.task_id})`
        )
      }
      // Only a real status update proves the connection works; the server accepts
      // sockets before checking the task, so onopen alone must not reset the count
      reconnectAttempts = 0
      if (statusData.status) {
        taskStatus.value = statusData.status
      }
      finished = handleTaskStatusData(statusData, context)
      if (finished) {
        closeTaskWebSocket()
      }
    } catch (e) {
      console.error('Failed to parse WebSocket message:', e)
      if (!socket.__manualClose && !finished && currentStep.value === 'generating') {
        closeTaskWebSocket()
        clearTaskFromStorage()
        currentTaskId.value = null
        taskStatus.value = ''
        errorMessage.value = '狀態更新格式錯誤或任務不一致，請稍後再試'
        currentStep.value = 'error'
        toast.add({
          severity: 'error',
          summary: '連線失敗',
          detail: errorMessage.value,
          life: 3000,
        })
      }
    }
  }

  const handleDisconnect = (event) => {
    if (socket.__manualClose || socket.__disconnectHandled || finished) return
    socket.__disconnectHandled = true
    if (currentStep.value !== 'generating') return
    if (taskWebSocket === socket) taskWebSocket = null

    // 1008: the task does not exist or belongs to someone else; retrying cannot help
    if (event?.code === 1008) {
      clearTaskFromStorage()
      currentTaskId.value = null
      taskStatus.value = ''
      errorMessage.value = TASK_ERROR_MESSAGES.expired
      currentStep.value = 'error'
      return
    }

    retryTaskConnection(taskId, context)
  }

  socket.onerror = handleDisconnect
  socket.onclose = handleDisconnect

  return true
}

const saveTaskToStorage = (taskId, displayInfo = {}) => {
  try {
    setLocalJson(TASK_STORAGE_KEY, {
      taskId,
      // Another account logging in on this browser must not resume this task
      userId: getCurrentUser()?.id ?? null,
      displayInfo, // Store only the presentation-ready fields
      timestamp: Date.now(),
      successToastShown: false,
    })
  } catch (e) {
    console.error('Failed to save task to storage:', e)
  }
}

const updateTaskInStorage = (taskId, updates = {}) => {
  try {
    const stored = loadTaskFromStorage()
    if (!stored || stored.taskId !== taskId) return

    setLocalJson(TASK_STORAGE_KEY, {
      ...stored,
      ...updates,
      displayInfo: updates.displayInfo
        ? { ...stored.displayInfo, ...updates.displayInfo }
        : stored.displayInfo,
    })
  } catch (e) {
    console.error('Failed to update task in storage:', e)
  }
}

const hasShownSuccessToastForTask = (taskId) => {
  try {
    const stored = loadTaskFromStorage()
    return Boolean(stored && stored.taskId === taskId && stored.successToastShown)
  } catch {
    return false
  }
}

const clearTaskFromStorage = () => {
  try {
    removeLocalItem(TASK_STORAGE_KEY)
  } catch (e) {
    console.error('Failed to clear task from storage:', e)
  }
}

const resetModalState = ({ keepTask = false } = {}) => {
  if (!keepTask) {
    clearTaskFromStorage()
  }
  currentStep.value = 'selectProfessor'
  errorMessage.value = ''
  result.value = null
  taskStatus.value = ''
  selectedArchiveIds.value = []
  availableArchives.value = []
  archiveTypeFilter.value = null
  currentTaskId.value = null
  availableProfessors.value = []
  selectedCourseId.value = null
  form.value = {
    category: null,
    course_name: null,
    professor: null,
  }
  closeArchivePreview()
  showApiKeyModal.value = false
  apiKeyForm.value.key = ''
}

const loadTaskFromStorage = () => {
  try {
    return getLocalJson(TASK_STORAGE_KEY)
  } catch (e) {
    console.error('Failed to load task from storage:', e)
  }
  return null
}

const taskStatusLabel = computed(() => {
  const status = (taskStatus.value || '').trim()
  if (!status) return ''

  const map = {
    pending: '等待處理中',
    in_progress: '生成中',
  }
  return map[status] || `狀態：${status}`
})

const taskStatusIcon = computed(() => {
  const status = (taskStatus.value || '').trim()
  const map = {
    pending: 'pi-clock',
    in_progress: 'pi-spin pi-sync',
  }
  return map[status] || 'pi-info-circle'
})

const resumeTask = async (taskId) => {
  reconnectAttempts = 0
  currentTaskId.value = taskId
  currentStep.value = 'generating'
  taskStatus.value = ''

  const started = await startTaskWebSocketStream(taskId, {
    category: form.value.category || 'resumed',
    courseName: form.value.course_name || 'resumed',
    professor: form.value.professor || 'resumed',
  })
  if (!started) {
    clearTaskFromStorage()
    currentTaskId.value = null
    taskStatus.value = ''
    errorMessage.value = '無法連接即時狀態服務，請稍後再試'
    currentStep.value = 'error'
    toast.add({
      severity: 'error',
      summary: '連線失敗',
      detail: errorMessage.value,
      life: 3000,
    })
  }
}

const generateExam = async () => {
  if (selectedArchiveIds.value.length === 0) return

  clearTaskFromStorage()
  currentStep.value = 'generating'
  taskStatus.value = ''

  try {
    const { data: taskData } = await aiExamService.generateMockExam({
      archive_ids: selectedArchiveIds.value,
    })

    const taskId = taskData.task_id
    currentTaskId.value = taskId

    saveTaskToStorage(taskId, {
      course_name: form.value.course_name,
      professor: form.value.professor,
    })

    const started = await startTaskWebSocketStream(taskId, {
      category: form.value.category,
      courseName: form.value.course_name,
      professor: form.value.professor,
    })
    if (!started) {
      clearTaskFromStorage()
      currentTaskId.value = null
      taskStatus.value = ''
      errorMessage.value = '無法連接即時狀態服務，請稍後再試'
      currentStep.value = 'error'
      toast.add({
        severity: 'error',
        summary: '連線失敗',
        detail: errorMessage.value,
        life: 3000,
      })
    }
  } catch (error) {
    console.error('AI generation error:', error)
    clearTaskFromStorage()

    // Handle specific error cases
    const activeTaskId = error.response?.headers?.['x-active-task-id']
    if (error.response?.status === 409 && activeTaskId) {
      // Follow the task that is already running instead of failing. It may be for
      // another course, so drop the current choice; the result fills it in.
      form.value.course_name = null
      form.value.professor = null
      saveTaskToStorage(activeTaskId, {})
      toast.add({
        severity: 'info',
        summary: '已有進行中的任務',
        detail: '正在接續您先前送出的生成任務',
        life: 3000,
      })
      await resumeTask(activeTaskId)
      return
    }
    if (error.response?.status === 409) {
      errorMessage.value = '您已有一個進行中的任務，請等待完成後再提交新任務'
      toast.add({
        severity: 'warn',
        summary: '任務衝突',
        detail: errorMessage.value,
        life: 3000,
      })
    } else {
      if (isUnauthorizedError(error)) {
        return
      }
      errorMessage.value = '提交失敗，請稍後再試'
      toast.add({
        severity: 'error',
        summary: '提交失敗',
        detail: errorMessage.value,
        life: 3000,
      })
    }

    currentStep.value = 'error'
  }
}

const copyContent = async () => {
  if (!result.value) return

  try {
    await navigator.clipboard.writeText(result.value.generated_content)
    toast.add({
      severity: 'success',
      summary: '複製成功',
      detail: '內容已複製到剪貼簿',
      life: 3000,
    })
  } catch (error) {
    console.error('Copy error:', error)
    toast.add({
      severity: 'error',
      summary: '複製失敗',
      detail: '無法複製到剪貼簿',
      life: 3000,
    })
  }
}

// The Markdown/KaTeX renderer is large, so it is only fetched once there is an exam to show
const examMarkdown = shallowRef(null)
let examMarkdownLoading = null
const loadExamMarkdown = () => {
  if (!examMarkdownLoading) {
    examMarkdownLoading = import('../utils/examMarkdown')
      .then((module) => {
        examMarkdown.value = module
        return module
      })
      .catch((error) => {
        // Let a later call retry, e.g. after a network hiccup
        examMarkdownLoading = null
        throw error
      })
  }
  return examMarkdownLoading
}

watch(
  () => result.value?.generated_content,
  (content) => {
    if (content) loadExamMarkdown().catch((error) => console.error('Load renderer error:', error))
  },
  { immediate: true }
)

// Sanitized HTML of the exam; the AI writes Markdown with LaTeX math
const renderedExam = computed(
  () => examMarkdown.value?.renderExamMarkdown(result.value?.generated_content) ?? ''
)

const examTitle = () => {
  const parts = [form.value?.course_name, form.value?.professor].filter(Boolean)
  return [...parts, '模擬試題'].join('_')
}

// Opens the print dialog, where the user picks "Save as PDF"
const downloadResult = async () => {
  if (!result.value) return

  try {
    const { printExam, renderExamMarkdown } = await loadExamMarkdown()
    await printExam({
      title: examTitle(),
      html: renderExamMarkdown(result.value.generated_content),
    })
    trackEvent(EVENTS.DOWNLOAD_AI_EXAM, { format: 'pdf' })
  } catch (error) {
    console.error('Print exam error:', error)
    toast.add({
      severity: 'error',
      summary: '無法開啟列印',
      detail: '請改用「複製」後貼到其他文件中',
      life: 4000,
    })
  }
}

const resetToSelect = () => {
  resetModalState({ keepTask: false })
}

const confirmRegenerate = () => {
  confirm.require({
    message:
      '你將回到一開始選擇的介面，並且現在的內容將無法再取得。如需保留請先下載。確定要繼續嗎？',
    header: '確認重新生成',
    icon: 'pi pi-exclamation-triangle',
    accept: () => {
      resetToSelect()
    },
  })
}

const handleVisibleChange = async (newVal) => {
  if (newVal) {
    if (closeResetTimeoutId) {
      clearTimeout(closeResetTimeoutId)
      closeResetTimeoutId = null
    }
    // Load API key status
    loadApiKeyStatus()

    // Check for unfinished task when modal opens
    let savedTask = loadTaskFromStorage()
    if (savedTask?.userId && savedTask.userId !== getCurrentUser()?.id) {
      clearTaskFromStorage()
      savedTask = null
    }
    if (savedTask && savedTask.taskId) {
      if (
        currentStep.value === 'result' &&
        currentTaskId.value === savedTask.taskId &&
        result.value
      ) {
        return
      }
      if (savedTask.displayInfo) {
        if (savedTask.displayInfo.course_name) {
          form.value.course_name = savedTask.displayInfo.course_name
        }
        if (savedTask.displayInfo.professor) {
          form.value.professor = savedTask.displayInfo.professor
        }
      }
      await resumeTask(savedTask.taskId)
    } else {
      // No saved task, go to professor selection
      currentStep.value = 'selectProfessor'
    }
  } else {
    closeTaskWebSocket()

    closeResetTimeoutId = setTimeout(() => {
      const savedTask = loadTaskFromStorage()
      const hasTask = Boolean(savedTask?.taskId || currentTaskId.value)
      resetModalState({ keepTask: hasTask })
    }, 300)
  }
}

watch(() => props.visible, handleVisibleChange)

// Navbar mounts the modal lazily the first time it opens, so it can start out visible
onMounted(() => {
  if (props.visible) handleVisibleChange(true)
})

onBeforeUnmount(() => {
  closeTaskWebSocket()
})

// API key helpers
const loadApiKeyStatus = async () => {
  try {
    const response = await aiExamService.getApiKeyStatus()
    apiKeyStatus.value = response.data

    // Automatically open the settings modal if no API key is configured
    if (!apiKeyStatus.value.has_api_key) {
      showApiKeyModal.value = true
    }
  } catch (error) {
    console.error('Failed to load API key status:', error)
  }
}

const openApiKeyModal = async () => {
  try {
    const response = await aiExamService.getApiKeyStatus()
    apiKeyStatus.value = response.data
    showApiKeyModal.value = true
  } catch (error) {
    console.error('Failed to load API key status:', error)
    showApiKeyModal.value = true
  }
}

const saveApiKey = async () => {
  if (!apiKeyForm.value.key.trim()) return

  apiKeyLoading.value = true
  try {
    const response = await aiExamService.updateApiKey(apiKeyForm.value.key)
    apiKeyStatus.value = response.data
    apiKeyForm.value.key = ''

    toast.add({
      severity: 'success',
      summary: '設定成功',
      detail: 'API Key 測試通過並已成功設定',
      life: 3000,
    })
  } catch (error) {
    console.error('Failed to save API key:', error)
    if (isUnauthorizedError(error)) {
      return
    }
    toast.add({
      severity: 'error',
      summary: '設定失敗',
      detail: '請確認 API Key 是否正確',
      life: 3000,
    })
  } finally {
    apiKeyLoading.value = false
  }
}

const clearApiKey = async () => {
  apiKeyLoading.value = true
  try {
    const response = await aiExamService.updateApiKey('')
    apiKeyStatus.value = response.data
    apiKeyForm.value.key = ''

    toast.add({
      severity: 'success',
      summary: '移除成功',
      detail: 'API Key 已移除',
      life: 3000,
    })
  } catch (error) {
    console.error('Failed to clear API key:', error)
    if (isUnauthorizedError(error)) {
      return
    }
    toast.add({
      severity: 'error',
      summary: '移除失敗',
      detail: 'API Key 移除失敗，請稍後再試',
      life: 3000,
    })
  } finally {
    apiKeyLoading.value = false
  }
}

const handleApiKeyModalClose = (visible) => {
  showApiKeyModal.value = visible

  if (!visible && !apiKeyStatus.value.has_api_key) {
    emit('update:visible', false)
  }
}

const handleUnauthorized = () => {
  showApiKeyModal.value = false
  emit('update:visible', false)
}

useUnauthorizedEvent(handleUnauthorized)
</script>

<style scoped>
.exam-content :deep(h1),
.exam-content :deep(h2),
.exam-content :deep(h3) {
  line-height: 1.3;
  margin: 1.2em 0 0.5em;
}
.exam-content :deep(h1) {
  font-size: 1.4rem;
}
.exam-content :deep(h2) {
  font-size: 1.2rem;
}
.exam-content :deep(h3) {
  font-size: 1.05rem;
}
.exam-content :deep(p),
.exam-content :deep(ul),
.exam-content :deep(ol) {
  margin: 0.5em 0;
}
.exam-content :deep(ol),
.exam-content :deep(ul) {
  padding-left: 1.5em;
}
.exam-content :deep(blockquote) {
  margin: 0 0 1em;
  padding: 0.5em 0.9em;
  border-left: 3px solid var(--border-color);
  color: var(--text-secondary);
}
.exam-content :deep(pre) {
  padding: 0.7em;
  border-radius: 6px;
  background: var(--bg-primary);
  overflow-x: auto;
}
.exam-content :deep(table) {
  border-collapse: collapse;
  margin: 0.8em 0;
}
.exam-content :deep(th),
.exam-content :deep(td) {
  border: 1px solid var(--border-color);
  padding: 0.3em 0.6em;
}
.exam-content :deep(.katex-display) {
  overflow-x: auto;
  overflow-y: hidden;
}
</style>
