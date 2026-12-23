<template>
  <div>
    <Dialog
      :visible="modelValue"
      @update:visible="$emit('update:modelValue', $event)"
      :modal="true"
      :draggable="false"
      :closeOnEscape="false"
      :closable="!uploading"
      :style="{ width: '700px', maxWidth: '90vw' }"
      :autoFocus="false"
      :pt="{
        root: { 'aria-label': '上傳考古題', 'aria-labelledby': null },
        content: { style: 'padding-bottom: 0' },
        footer: { style: 'padding-top: 1rem' },
      }"
    >
      <template #header>
        <div class="flex align-items-center gap-2.5">
          <i class="pi pi-cloud-upload text-2xl" />
          <div class="text-xl leading-tight font-semibold">上傳考古題</div>
        </div>
      </template>
      <UploadProgress v-if="progress" v-bind="progress" />
      <Stepper v-else ref="stepper" :value="uploadStep" @update:value="uploadStep = $event" linear>
        <StepList class="upload-steps">
          <Step value="1">選擇課程</Step>
          <Step value="2">考試資訊</Step>
          <Step value="3">上傳檔案</Step>
          <Step value="4">確認資訊</Step>
        </StepList>

        <StepPanels class="upload-panels">
          <StepPanel value="1">
            <div class="flex flex-column gap-4">
              <div class="flex flex-column gap-2">
                <label>課程類別</label>
                <Select
                  v-model="form.category"
                  :options="CATEGORY_OPTIONS"
                  optionLabel="name"
                  optionValue="value"
                  placeholder="選擇課程類別"
                  class="w-full"
                />
              </div>

              <div class="flex flex-column gap-2">
                <label>課程名稱</label>
                <AutoComplete
                  v-model="form.subject"
                  :suggestions="availableSubjects"
                  @complete="searchSubject"
                  @option-select="onSubjectSelect"
                  @focus="() => searchSubject({ query: '' })"
                  @click="() => searchSubject({ query: '' })"
                  optionLabel="name"
                  placeholder="搜尋或輸入課程名稱"
                  class="w-full"
                  :disabled="!form.category"
                  dropdown
                  completeOnFocus
                  :minLength="0"
                  autoHighlight="true"
                >
                  <template #item="{ item }">
                    <div>{{ item.name }}</div>
                  </template>
                </AutoComplete>
                <small class="text-gray-500">如果課程名稱不在列表上，可自行輸入新增</small>
              </div>

              <div class="flex flex-column gap-2">
                <label>授課教授</label>
                <AutoComplete
                  :modelValue="form.professor"
                  @update:modelValue="(val) => (form.professor = val)"
                  :suggestions="availableProfessors"
                  @complete="searchProfessor"
                  @option-select="onProfessorSelect"
                  @focus="() => searchProfessor({ query: '' })"
                  @click="() => searchProfessor({ query: '' })"
                  optionLabel="name"
                  placeholder="搜尋或輸入授課教授"
                  class="w-full"
                  :disabled="!form.subject"
                  dropdown
                  completeOnFocus
                  :minLength="0"
                  autoHighlight="true"
                >
                  <template #item="{ item }">
                    <div>{{ item.name }}</div>
                  </template>
                </AutoComplete>
                <small class="text-gray-500">如果授課教授不在列表上，可自行輸入新增</small>
              </div>
            </div>
          </StepPanel>

          <StepPanel value="2">
            <div class="flex flex-column gap-4">
              <div class="flex flex-column gap-2">
                <label>考試年份</label>
                <DatePicker
                  v-model="form.academicYear"
                  view="year"
                  dateFormat="yy"
                  :showIcon="true"
                  placeholder="選擇考試年份"
                  class="w-full"
                  :maxDate="new Date()"
                  :minDate="new Date(2000, 0, 1)"
                />
              </div>

              <div class="flex flex-column gap-2">
                <label>考試類型</label>
                <Select
                  v-model="form.type"
                  :options="ARCHIVE_TYPE_OPTIONS"
                  optionLabel="name"
                  optionValue="value"
                  placeholder="選擇考試類型"
                  class="w-full"
                />
              </div>

              <div class="flex flex-column gap-2">
                <label for="filename-input">考試名稱</label>
                <div class="relative w-full">
                  <InputText
                    id="filename-input"
                    v-model="form.filename"
                    placeholder="輸入考試名稱"
                    class="w-full pr-8"
                    :invalid="!!(form.filename && !isFilenameValid)"
                    :maxlength="30"
                    @input="validateFilename"
                  />
                  <i
                    v-if="isFilenameValid && form.filename"
                    class="pi pi-check text-green-500 absolute right-3 top-1/2 -mt-2"
                  />
                  <i
                    v-else-if="form.filename"
                    class="pi pi-times text-red-500 absolute right-3 top-1/2 -mt-2"
                  />
                </div>
                <Message
                  v-if="form.filename && !isFilenameValid"
                  severity="error"
                  size="small"
                  variant="simple"
                >
                  名稱格式必須是小寫英文，如需加入數字需加在結尾（如：midterm1、final、quiz3）
                </Message>
                <small v-else class="text-gray-500">
                  請輸入小寫英文，如需加入數字需加在結尾（如：midterm1、final、quiz3）
                </small>
              </div>

              <div class="flex align-items-center gap-2">
                <Checkbox v-model="form.hasAnswers" :binary="true" inputId="upload-has-answers" />
                <label for="upload-has-answers">附解答</label>
              </div>
            </div>
          </StepPanel>

          <StepPanel value="3">
            <div class="flex flex-column gap-4">
              <FileUpload
                ref="fileUpload"
                accept="application/pdf"
                :maxFileSize="10 * 1024 * 1024"
                class="w-full"
                @select="onFileSelect"
                :multiple="false"
                :auto="false"
              >
                <template #header="{ chooseCallback }">
                  <div class="flex justify-between items-center flex-1 gap-4">
                    <div class="flex gap-2">
                      <Button
                        @click="chooseCallback()"
                        icon="pi pi-file-pdf"
                        rounded
                        outlined
                        severity="secondary"
                        label="選擇檔案"
                      ></Button>
                    </div>
                    <div v-if="form.file" class="text-sm text-500">
                      {{ formatFileSize(form.file.size) }} / 10MB
                    </div>
                  </div>
                </template>

                <template #content="{ removeFileCallback }">
                  <div v-if="form.file" class="flex flex-col gap">
                    <div class="p-4 surface-50 border-1 border-round">
                      <div class="flex align-items-center gap-3">
                        <i class="pi pi-file-pdf text-2xl"></i>
                        <div class="flex-1">
                          <div class="font-semibold text-overflow-ellipsis overflow-hidden">
                            {{ form.file.name }}
                          </div>
                          <div class="text-sm text-500">
                            {{ formatFileSize(form.file.size) }}
                          </div>
                        </div>
                        <Button
                          icon="pi pi-times"
                          @click="clearSelectedFile(removeFileCallback)"
                          outlined
                          rounded
                          severity="danger"
                          size="small"
                        />
                      </div>
                    </div>
                  </div>
                </template>

                <template #empty>
                  <div
                    v-if="!form.file"
                    class="flex align-items-center justify-content-center flex-column p-5 border-1 border-dashed border-round"
                  >
                    <i
                      class="pi pi-cloud-upload border-2 border-round p-5 text-4xl text-500 mb-3"
                    ></i>
                    <p class="m-0 text-600">將 PDF 檔案拖放至此處以上傳</p>
                    <p class="m-0 text-sm text-500 mt-2">僅接受 PDF 檔案，檔案大小最大 10MB</p>
                  </div>
                </template>
              </FileUpload>
              <Message v-if="sameFile" severity="warn" class="same-file">
                <div class="flex align-items-center gap-3">
                  <span class="flex-1">
                    已有相同的檔案：{{ sameFile.course_name }} {{ sameFile.academic_year }}
                    {{ getArchiveTypeName(sameFile.archive_type) }}
                  </span>
                  <Button
                    label="檢視"
                    icon="pi pi-eye"
                    severity="secondary"
                    size="small"
                    class="flex-none"
                    @click="previewSameFile"
                  />
                </div>
              </Message>
              <AttachmentPicker v-model="form.attachments" />
            </div>
          </StepPanel>

          <StepPanel v-slot="{ activateCallback }" value="4">
            <div class="flex flex-column gap-4">
              <div class="upload-summary">
                <section v-for="part in summary" :key="part.step">
                  <header>
                    <i :class="part.icon"></i>
                    <h3>{{ part.title }}</h3>
                    <Button
                      label="修改"
                      icon="pi pi-pencil"
                      severity="secondary"
                      size="small"
                      text
                      :aria-label="`修改${part.title}`"
                      @click="activateCallback(part.step)"
                    />
                  </header>
                  <dl v-if="part.fields">
                    <template v-for="[label, value] in part.fields" :key="label">
                      <dt>{{ label }}</dt>
                      <dd>{{ value }}</dd>
                    </template>
                  </dl>
                  <template v-else-if="form.file">
                    <div class="upload-summary-file">{{ form.file.name }}</div>
                    <small>{{ formatFileSize(form.file.size) }}</small>
                    <div v-if="form.attachments.length" class="upload-summary-attachments">
                      附件 {{ form.attachments.length }} 個
                    </div>
                  </template>
                </section>
              </div>
            </div>
          </StepPanel>
        </StepPanels>
      </Stepper>

      <!-- Outside the content, so the buttons stay in view while a long step scrolls -->
      <template #footer>
        <Button
          v-if="uploading && progress"
          label="取消上傳"
          icon="pi pi-times"
          severity="secondary"
          @click="cancelUpload.abort()"
        />
        <Button
          v-else-if="progress"
          :label="progress.step === 'done' ? '關閉' : '於背景處理'"
          :icon="progress.step === 'done' ? 'pi pi-times' : 'pi pi-window-minimize'"
          severity="secondary"
          @click="$emit('update:modelValue', false)"
        />
        <template v-else>
          <Button
            v-if="uploadStep !== '1'"
            label="上一步"
            icon="pi pi-arrow-left"
            severity="secondary"
            class="mr-auto"
            @click="goToStep(-1)"
          />
          <Button
            v-if="uploadStep !== '4'"
            label="下一步"
            icon="pi pi-arrow-right"
            :disabled="!canGoOn"
            @click="goToStep(1)"
          />
          <template v-else>
            <Button icon="pi pi-eye" label="預覽" severity="secondary" @click="previewUploadFile" />
            <Button
              label="上傳"
              icon="pi pi-upload"
              severity="success"
              @click="handleUpload"
              :loading="uploading"
              :disabled="!canUpload"
            />
          </template>
        </template>
      </template>
    </Dialog>

    <PdfPreviewModal
      v-if="uploadPreviewMounted"
      :visible="showUploadPreview"
      @update:visible="showUploadPreview = $event"
      :previewUrl="uploadPreviewUrl"
      v-bind="uploadPreviewDetails"
      :loading="uploadPreviewLoading"
      :error="uploadPreviewError"
      :showDownload="false"
      @hide="closeUploadPreview"
      @error="handleUploadPreviewError"
    />
  </div>
</template>

<script setup>
import {
  CATEGORY_OPTIONS,
  ARCHIVE_TYPE_OPTIONS,
  getCategoryName,
  getArchiveTypeName,
} from '../constants/archive'
import { ref, computed, watch, nextTick, defineAsyncComponent, onBeforeUnmount } from 'vue'
import { useToast } from 'primevue/usetoast'
import { courseService, archiveService } from '../api'
import { trackEvent, EVENTS } from '../utils/analytics'
import { notifyError } from '../utils/notifyError'
import { useMountOnce } from '../utils/useMountOnce'
import { formatFileSize } from '../utils/fileSize'
import { sha256Hex } from '../utils/fileHash'
import { attachmentIds, hasProblem, uploadAttachments } from '../utils/attachments'
import AttachmentPicker from './AttachmentPicker.vue'
import UploadProgress from './UploadProgress.vue'

const PdfPreviewModal = defineAsyncComponent(() => import('./PdfPreviewModal.vue'))

const props = defineProps({
  modelValue: {
    type: Boolean,
    required: true,
  },
  coursesList: {
    type: Object,
    required: true,
  },
})

const emit = defineEmits(['update:modelValue', 'upload-success'])

const toast = useToast()

const MAX_FILE_BYTES = 10 * 1024 * 1024

// Backend 400 details shown to the user in Chinese
const UPLOAD_ERROR_MESSAGES = {
  'File size exceeds 10MB limit': '檔案超過 10MB 上限',
  'File is not a valid PDF': '檔案不是有效的 PDF',
  'Only PDF files are allowed': '僅接受 PDF 檔案',
  'File contains malware': '檔案未通過安全性掃描，無法上傳',
  'Attachment not found': '附件放太久已失效，請移除後重新加入',
  'PDF contains scripts or attachments':
    '此 PDF 含有程式碼或附件，無法上傳。請用瀏覽器開啟後「列印」另存為 PDF，再上傳新的檔案。',
}

class PdfPrepareError extends Error {}

const describeInvalidFile = (file) => {
  const isPdf = file.type === 'application/pdf' || /\.pdf$/i.test(file.name || '')
  if (!isPdf) return '僅接受 PDF 檔案'
  if (file.size > MAX_FILE_BYTES) return '檔案超過 10MB 上限'
  return null
}

// pdf-lib is large and only needed at upload time, but asked for when the dialog opens,
// like the preview: if a deploy replaced them meanwhile the page reloads, which must not cost a filled-in form
const loadPdfLib = () => import('pdf-lib')
watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    loadPdfLib().catch(() => {})
    import('./PdfPreviewModal.vue').catch(() => {})
  },
  { immediate: true }
)

// Strip author and other metadata so uploads stay anonymous
const prepareAnonymousPdf = async (file) => {
  const { PDFDocument } = await loadPdfLib()
  let pdfDoc
  try {
    pdfDoc = await PDFDocument.load(await file.arrayBuffer())
  } catch (error) {
    console.error('PDF load error:', error)
    throw new PdfPrepareError(
      /is encrypted/.test(error?.message || '')
        ? '此 PDF 有密碼保護或使用限制，無法處理。請用瀏覽器開啟後「列印」另存為 PDF，再上傳新的檔案。'
        : '無法讀取這個 PDF，請確認檔案沒有損毀。'
    )
  }
  pdfDoc.setTitle('')
  pdfDoc.setAuthor('')
  pdfDoc.setSubject('')
  pdfDoc.setKeywords([])
  pdfDoc.setProducer('')
  pdfDoc.setCreator('')
  pdfDoc.setCreationDate(new Date())
  pdfDoc.setModificationDate(new Date())
  const pdfBytes = await pdfDoc.save()
  return new File([new Blob([pdfBytes], { type: 'application/pdf' })], file.name, {
    type: 'application/pdf',
  })
}

const describeUploadError = (error) => {
  if (error instanceof PdfPrepareError) return error.message
  const status = error?.response?.status
  if (status === 429) return '上傳次數已達上限，請稍後再試'
  if (status === 503) return '系統忙碌中，請稍後再試'
  const detail = error?.response?.data?.detail
  if (status === 400 && typeof detail === 'string') {
    if (detail.endsWith('cannot be empty')) return '課程、教授與考試名稱不可空白'
    if (UPLOAD_ERROR_MESSAGES[detail]) return UPLOAD_ERROR_MESSAGES[detail]
  }
  return '發生錯誤，請稍後再試'
}

const form = ref({
  category: null,
  subject: null,
  subjectId: null,
  professor: null,
  filename: '',
  type: null,
  hasAnswers: false,
  academicYear: null,
  file: null,
  attachments: [],
})

const uploadStep = ref('1')
const uploading = ref(false)
// What UploadProgress shows; null while the form is shown
const progress = ref(null)
const fileUpload = ref(null)
const uploadFormProfessors = ref([])
const isFilenameValid = ref(false)

const showUploadPreview = ref(false)
const uploadPreviewMounted = useMountOnce(showUploadPreview)
const uploadPreviewUrl = ref('')
const uploadPreviewLoading = ref(false)
const uploadPreviewError = ref(false)
// The preview shows either the picked file or the exam on the site that is the same
const previewsSameFile = ref(false)

const uploadPreviewDetails = computed(() => {
  if (previewsSameFile.value && sameFile.value) {
    return {
      title: sameFile.value.name,
      academicYear: sameFile.value.academic_year,
      archiveType: sameFile.value.archive_type,
      courseName: sameFile.value.course_name,
      professorName: sameFile.value.professor,
    }
  }
  const nameOf = (value) => (typeof value === 'string' ? value : value?.name || '')
  return {
    title: form.value.file?.name ?? '',
    academicYear: form.value.academicYear,
    archiveType: form.value.type || '',
    courseName: nameOf(form.value.subject),
    professorName: nameOf(form.value.professor),
  }
})

// An exam on the site with exactly the picked file; it can still be uploaded
const sameFile = ref(null)
let fileHash = null
watch(
  () => form.value.file,
  async (file) => {
    sameFile.value = null
    fileHash = null
    if (!file) return
    try {
      const hash = await sha256Hex(file)
      if (!hash || form.value.file !== file) return
      fileHash = hash
      const { data } = await archiveService.findSameFile(hash)
      if (form.value.file === file) sameFile.value = data
    } catch (error) {
      // Only a hint, so uploading goes on without it
      console.error('Same file check error:', error)
    }
  }
)

const availableSubjects = ref([])
const availableProfessors = ref([])

const canGoToStep2 = computed(() => {
  return form.value.category && form.value.subject && form.value.professor
})

const canGoToStep3 = computed(() => {
  return form.value.academicYear && form.value.type && form.value.filename && isFilenameValid.value
})

const canGoToStep4 = computed(() => form.value.file && !hasProblem(form.value.attachments))

const canGoOn = computed(
  () => ({ 1: canGoToStep2.value, 2: canGoToStep3.value, 3: canGoToStep4.value })[uploadStep.value]
)

function goToStep(change) {
  uploadStep.value = String(Number(uploadStep.value) + change)
}

// The steps share one scrolling area, so a long step would leave the next one scrolled down
const stepper = ref(null)
watch(
  uploadStep,
  () => {
    const content = stepper.value?.$el.closest('.p-dialog-content')
    if (content) content.scrollTop = 0
  },
  { flush: 'post' }
)

// What the last step shows for each step before it
const summary = computed(() => [
  {
    step: '1',
    title: '課程',
    icon: 'pi pi-book',
    fields: [
      ['課程類別', getCategoryName(form.value.category)],
      ['課程名稱', form.value.subject],
      ['授課教授', form.value.professor],
    ],
  },
  {
    step: '2',
    title: '考試',
    icon: 'pi pi-calendar',
    fields: [
      ['考試年份', form.value.academicYear?.getFullYear()],
      ['考試類型', getArchiveTypeName(form.value.type)],
      ['考試名稱', form.value.filename],
      ['附解答', form.value.hasAnswers ? '是' : '否'],
    ],
  },
  { step: '3', title: '檔案', icon: 'pi pi-file-pdf' },
])

const canUpload = computed(() => {
  return (
    canGoToStep4.value &&
    form.value.category &&
    form.value.subject &&
    form.value.professor &&
    form.value.academicYear &&
    form.value.type &&
    form.value.filename
  )
})

function validateFilename() {
  const regex = /^[a-z]+[0-9]*$/
  isFilenameValid.value = regex.test(form.value.filename)
}

// Name of the course picked from the list; typing anything else means a new course
let pickedSubjectName = null
// Only the latest professor request may fill the list
let professorsRequestSeq = 0

async function fetchProfessorsForSubject(subjectId) {
  const requestSeq = ++professorsRequestSeq
  if (!subjectId) {
    uploadFormProfessors.value = []
    return
  }

  try {
    const professors = await courseService.getCourseProfessors(subjectId)
    if (requestSeq !== professorsRequestSeq) return

    uploadFormProfessors.value = professors.map((professor) => ({
      name: professor,
      code: professor,
    }))
  } catch (error) {
    if (requestSeq !== professorsRequestSeq) return
    console.error('Error fetching professors for subject:', error)
    uploadFormProfessors.value = []
  }
}

// Stops the upload under way; the form stays filled in
let cancelUpload = null

const handleUpload = async () => {
  cancelUpload = new AbortController()
  const { signal } = cancelUpload
  try {
    uploading.value = true

    const cleanFile = await prepareAnonymousPdf(form.value.file)
    // Nothing is saved unless every file is fine
    if (!(await sendAttachments(signal))) return

    const formData = new FormData()
    formData.append('file', cleanFile)
    formData.append('subject', String(form.value.subject ?? '').trim())
    formData.append('category', form.value.category)
    formData.append('professor', String(form.value.professor ?? '').trim())
    formData.append('archive_type', form.value.type)
    formData.append('has_answers', form.value.hasAnswers)
    formData.append('filename', String(form.value.filename ?? '').trim())
    const year = new Date(form.value.academicYear).getFullYear()
    formData.append('academic_year', year)
    formData.append('attachment_ids', attachmentIds(form.value.attachments))
    if (fileHash) formData.append('original_sha256', fileHash)

    progress.value = { step: 'uploading', percent: 0 }
    const { data: uploaded } = await archiveService.uploadArchive(
      formData,
      (percent) => {
        progress.value = { step: percent < 100 ? 'uploading' : 'checking', percent }
      },
      signal
    )

    emit('upload-success', uploaded)
    if (props.modelValue) followProcessing(uploaded.archive)
  } catch (error) {
    progress.value = null
    if (signal.aborted) return
    notifyError(toast, error, {
      log: 'Upload error:',
      summary: '上傳失敗',
      detail: describeUploadError(error),
      life: error instanceof PdfPrepareError ? 8000 : 3000,
    })
  } finally {
    uploading.value = false
  }
}

// Goes back to the attachments when some were refused
async function sendAttachments(signal) {
  if (!form.value.attachments.length) return true
  form.value.attachments = await uploadAttachments(
    form.value.attachments,
    {
      archive_name: [
        String(form.value.subject).trim(),
        new Date(form.value.academicYear).getFullYear(),
        form.value.filename.trim(),
      ].join(' '),
    },
    (percent) => {
      progress.value =
        percent < 100
          ? { step: 'uploading', percent, label: '附件上傳中' }
          : { step: 'checking', label: '附件安全性掃描中' }
    },
    signal
  )
  if (!hasProblem(form.value.attachments)) return true
  progress.value = null
  uploadStep.value = '3'
  toast.add({
    severity: 'error',
    summary: '上傳失敗',
    detail: '有附件未通過，請移除後再上傳',
    life: 5000,
  })
  return false
}

const PROCESSING_POLL_MS = 1000
let pollTimer = null
// Only the upload shown last may move the animation
let followSeq = 0

// The file is already on the site; this only shows what the server still does with it
function followProcessing(archive) {
  const seq = ++followSeq
  const show = (step, sizeAfter = 0) => {
    progress.value = { step, sizeBefore: archive.file_size, sizeAfter }
  }
  const poll = async () => {
    try {
      const { data } = await archiveService.getProcessingStatus(archive.id)
      if (seq !== followSeq) return
      show(data.step, data.file_size ?? 0)
      if (data.step === 'done') return
    } catch (error) {
      if (seq !== followSeq) return
      console.error('Processing status error:', error)
    }
    pollTimer = setTimeout(poll, PROCESSING_POLL_MS)
  }
  show('waiting')
  poll()
}

function stopFollowing() {
  followSeq++
  clearTimeout(pollTimer)
}
onBeforeUnmount(stopFollowing)

const onFileSelect = (event) => {
  // FileUpload drops files that fail its own checks without telling the user,
  // so look at what was actually picked and explain why it cannot be used.
  const picked = event.originalEvent?.dataTransfer?.files ?? event.originalEvent?.target?.files
  const newFile = picked?.[0] ?? event.files?.[0]

  fileUpload.value?.clear?.()
  if (!newFile) return

  const problem = describeInvalidFile(newFile)
  if (problem) {
    toast.add({ severity: 'warn', summary: '無法使用此檔案', detail: problem, life: 4000 })
    return
  }

  form.value.file = null
  nextTick(() => {
    form.value.file = newFile
  })
}

function clearSelectedFile(removeFileCallback) {
  if (removeFileCallback) removeFileCallback(0)
  form.value.file = null
  if (fileUpload.value) {
    fileUpload.value.clear()
  }
}

function previewUploadFile() {
  if (!form.value.file) return

  previewsSameFile.value = false
  uploadPreviewLoading.value = true
  uploadPreviewError.value = false

  try {
    const fileUrl = URL.createObjectURL(new Blob([form.value.file], { type: 'application/pdf' }))
    uploadPreviewUrl.value = fileUrl
    showUploadPreview.value = true

    trackEvent(EVENTS.PREVIEW_ARCHIVE, {
      context: 'upload-dialog',
      fileName: form.value.filename,
      fileSize: form.value.file.size,
    })
  } catch (error) {
    console.error('Preview error:', error)
    uploadPreviewError.value = true
    toast.add({
      severity: 'error',
      summary: '預覽失敗',
      detail: '無法預覽檔案',
      life: 3000,
    })
  } finally {
    uploadPreviewLoading.value = false
  }
}

async function previewSameFile() {
  const { id, course_id: courseId } = sameFile.value
  previewsSameFile.value = true
  uploadPreviewLoading.value = true
  uploadPreviewError.value = false
  showUploadPreview.value = true
  try {
    const { data } = await archiveService.getArchivePreviewUrl(courseId, id)
    uploadPreviewUrl.value = data.url
  } catch (error) {
    uploadPreviewError.value = true
    notifyError(toast, error, {
      log: 'Same file preview error:',
      summary: '預覽失敗',
      detail: '無法取得預覽連結',
    })
  } finally {
    uploadPreviewLoading.value = false
  }
}

function handleUploadPreviewError() {
  uploadPreviewError.value = true
}

function closeUploadPreview() {
  showUploadPreview.value = false
  if (uploadPreviewUrl.value) {
    URL.revokeObjectURL(uploadPreviewUrl.value)
    uploadPreviewUrl.value = ''
  }
  uploadPreviewError.value = false
}

const searchSubject = (event) => {
  const query = event?.query?.toLowerCase() || ''
  const subjects = props.coursesList[form.value.category] || []
  const filteredSubjects = subjects
    .map((course) => ({
      name: course.name,
      code: course.id,
    }))
    .filter((subject) => subject.name.toLowerCase().includes(query))
    .sort((a, b) => a.name.localeCompare(b.name))

  availableSubjects.value = filteredSubjects
}

const searchProfessor = (event) => {
  const query = event?.query?.toLowerCase() || ''
  const filteredProfessors = uploadFormProfessors.value
    .filter((professor) => professor.name.toLowerCase().includes(query))
    .sort((a, b) => a.name.localeCompare(b.name))

  availableProfessors.value = filteredProfessors
}

const onSubjectSelect = (event) => {
  pickedSubjectName = event.value.name
  form.value.subject = event.value.name
  form.value.subjectId = event.value.code
  fetchProfessorsForSubject(event.value.code)
}

const onProfessorSelect = (event) => {
  if (event.value && typeof event.value === 'object') {
    form.value.professor = event.value.name
  }
}

watch(
  () => form.value.category,
  () => {
    form.value.subject = null
    form.value.subjectId = null
    form.value.professor = null
  }
)

watch(
  () => form.value.subject,
  (newSubject) => {
    form.value.professor = null
    const subjectName = typeof newSubject === 'string' ? newSubject : newSubject?.name
    if (!subjectName || subjectName !== pickedSubjectName) {
      // The text no longer names the picked course, so its professors don't apply
      pickedSubjectName = null
      form.value.subjectId = null
      fetchProfessorsForSubject(null)
    }
  }
)

watch(
  () => props.modelValue,
  (newValue, oldValue) => {
    if (oldValue === true && newValue === false) {
      resetForm()
    }
  }
)

function resetForm() {
  stopFollowing()
  progress.value = null
  form.value = {
    category: null,
    subject: null,
    subjectId: null,
    professor: null,
    filename: '',
    type: null,
    hasAnswers: false,
    academicYear: null,
    file: null,
    attachments: [],
  }
  uploadStep.value = '1'
  isFilenameValid.value = false
  availableSubjects.value = []
  availableProfessors.value = []
  uploadFormProfessors.value = []

  if (fileUpload.value) {
    fileUpload.value.clear()
  }

  closeUploadPreview()
}
</script>

<style scoped>
.upload-summary {
  border: 1px solid var(--p-content-border-color);
  border-radius: 12px;
}

.upload-summary section {
  padding: 0.625rem 1rem 0.75rem;
}

.upload-summary section + section {
  border-top: 1px solid var(--p-content-border-color);
}

.upload-summary header {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin-bottom: 0.25rem;
}

.upload-summary header > i {
  color: var(--p-primary-color);
}

.upload-summary h3 {
  flex: 1;
  margin: 0;
  font-size: 1rem;
  font-weight: 600;
}

/* In line with the values below despite the button's own padding */
.upload-summary header :deep(.p-button) {
  margin-right: -0.625rem;
}

.upload-summary dl {
  display: grid;
  grid-template-columns: 5rem 1fr;
  gap: 0.4rem 0.75rem;
  margin: 0;
}

.upload-summary dt,
.upload-summary small {
  color: var(--p-text-muted-color);
}

.upload-summary dd,
.upload-summary-file {
  min-width: 0;
  margin: 0;
  overflow-wrap: anywhere;
}

.upload-summary-attachments {
  margin-top: 0.5rem;
  color: var(--p-text-muted-color);
}

/* In line with the buttons of the footer, which brings its own space above them */
.upload-panels {
  padding-inline: 0;
  padding-bottom: 0;
}

/* Four titles do not fit on a phone; the current one says where you are */
@media (max-width: 640px) {
  .upload-steps :deep(.p-step:not(.p-step-active) .p-step-title) {
    display: none;
  }
}
</style>
