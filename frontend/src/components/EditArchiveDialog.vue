<template>
  <Dialog
    :visible="visible"
    @update:visible="visible = $event"
    :modal="true"
    :draggable="false"
    :closeOnEscape="false"
    :closable="!editLoading"
    header="編輯考古題"
    :style="{ width: '600px', maxWidth: '90vw' }"
    :autoFocus="false"
  >
    <div class="flex flex-column">
      <div class="flex flex-column gap-2">
        <label>考試名稱</label>
        <InputText v-model="editForm.name" placeholder="輸入考試名稱" class="w-full" />
      </div>

      <div class="flex flex-column gap-2 mt-3">
        <label>授課教授</label>
        <AutoComplete
          :modelValue="editForm.professor"
          @update:modelValue="(val) => (editForm.professor = val)"
          :suggestions="availableEditProfessors"
          @complete="searchEditProfessor"
          @option-select="onEditProfessorSelect"
          @focus="() => searchEditProfessor({ query: '' })"
          @click="() => searchEditProfessor({ query: '' })"
          optionLabel="name"
          placeholder="選擇授課教授"
          class="w-full"
          dropdown
          completeOnFocus
          :minLength="0"
          autoHighlight="true"
        />
      </div>

      <div class="flex flex-column gap-2 mt-3">
        <label>考試年份</label>
        <DatePicker
          v-model="editForm.academicYear"
          view="year"
          dateFormat="yy"
          :showIcon="true"
          placeholder="選擇考試年份"
          class="w-full"
          :maxDate="new Date()"
          :minDate="new Date(2000, 0, 1)"
        />
      </div>

      <div class="flex flex-column gap-2 mt-3">
        <label>考試類型</label>
        <Select
          v-model="editForm.type"
          :options="ARCHIVE_TYPE_OPTIONS"
          optionLabel="name"
          optionValue="value"
          placeholder="選擇考試類型"
          class="w-full"
        />
      </div>

      <div class="flex align-items-center gap-2 mt-3">
        <Checkbox v-model="editForm.hasAnswers" :binary="true" inputId="edit-has-answers" />
        <label for="edit-has-answers">附解答</label>
      </div>

      <AttachmentPicker v-model="editForm.attachments" :disabled="editLoading" class="mt-3" />

      <Divider class="mt-3" />

      <div class="flex align-items-center gap-2">
        <Checkbox v-model="editForm.shouldTransfer" :binary="true" inputId="edit-should-transfer" />
        <label for="edit-should-transfer" class="font-semibold">轉移到其他課程</label>
      </div>

      <div v-if="editForm.shouldTransfer" class="flex flex-column pl-4 mt-3">
        <div class="flex flex-column gap-2">
          <label>目標課程類別</label>
          <Select
            v-model="editForm.targetCategory"
            :options="categoryOptions"
            optionLabel="name"
            optionValue="value"
            placeholder="選擇課程類別"
            class="w-full"
          />
        </div>

        <div class="flex flex-column gap-2 mt-3">
          <label>目標課程名稱</label>
          <AutoComplete
            v-model="editForm.targetCourse"
            :suggestions="availableCoursesForTransfer"
            @complete="searchTargetCourse"
            @option-select="onTargetCourseSelect"
            @focus="() => searchTargetCourse({ query: '' })"
            @click="() => searchTargetCourse({ query: '' })"
            optionLabel="label"
            placeholder="搜尋或輸入目標課程名稱"
            class="w-full"
            :disabled="!editForm.targetCategory"
            dropdown
            completeOnFocus
            :minLength="0"
            autoHighlight="true"
          />
        </div>
      </div>
    </div>
    <template #footer>
      <Button
        label="取消"
        icon="pi pi-times"
        severity="secondary"
        :disabled="editLoading"
        @click="closeDialog"
      />
      <Button
        :label="editForm.shouldTransfer ? '儲存並轉移' : '儲存'"
        :icon="editForm.shouldTransfer ? 'pi pi-arrow-right-arrow-left' : 'pi pi-check'"
        severity="success"
        @click="handleEdit"
        :loading="editLoading"
        :disabled="
          !isComplete ||
          hasProblem(editForm.attachments) ||
          (editForm.shouldTransfer && !hasTransferTarget)
        "
      />
    </template>
  </Dialog>
</template>

<script setup>
import { useToast } from 'primevue/usetoast'
import { ref, computed, watch } from 'vue'
import { archiveService } from '../api'
import { trackEvent, EVENTS } from '../utils/analytics'
import { notifyError } from '../utils/notifyError'
import { attachmentIds, hasProblem, uploadAttachments } from '../utils/attachments'
import { ARCHIVE_TYPE_OPTIONS } from '../constants/archive'
import AttachmentPicker from './AttachmentPicker.vue'

// Admin-only, so it is loaded on demand together with its DatePicker and AutoComplete
const visible = defineModel('visible', { type: Boolean, default: false })

const props = defineProps({
  archive: { type: Object, default: null },
  courseId: { type: [Number, String], default: null },
  coursesList: { type: Object, required: true },
  categoryOptions: { type: Array, required: true },
  // Professors of the current course, as { name, code }
  professors: { type: Array, default: () => [] },
  // Told what was saved
  refresh: { type: Function, default: null },
})

const toast = useToast()

const emptyForm = () => ({
  id: null,
  // The page may open another course while this one is edited
  courseId: null,
  name: '',
  professor: '',
  type: '',
  hasAnswers: false,
  academicYear: null,
  attachments: [],
  // As they were when the dialog opened
  knownAttachments: [],
  shouldTransfer: false,
  targetCategory: null,
  targetCourse: null,
  targetCourseId: null,
})

const editForm = ref(emptyForm())
const editLoading = ref(false)
const availableEditProfessors = ref([])
const availableCoursesForTransfer = ref([])

function fillForm(archive) {
  editForm.value = {
    ...emptyForm(),
    id: archive.id,
    courseId: props.courseId,
    name: archive.name,
    professor: archive.professor,
    type: archive.type,
    hasAnswers: archive.hasAnswers,
    academicYear: archive.year ? new Date(parseInt(archive.year), 0, 1) : null,
    attachments: [...(archive.attachments ?? [])],
    knownAttachments: archive.attachments ?? [],
  }
  availableEditProfessors.value = props.professors
}

watch(
  visible,
  (isVisible) => {
    if (isVisible && props.archive) fillForm(props.archive)
  },
  { immediate: true }
)

function closeDialog() {
  visible.value = false
  editForm.value = emptyForm()
}

const allAvailableCoursesForTransfer = computed(() => {
  if (!editForm.value.targetCategory || !props.coursesList) {
    return []
  }

  const categoryData = props.coursesList[editForm.value.targetCategory]
  if (!categoryData) {
    return []
  }

  return categoryData
    .filter((course) => course.id !== editForm.value.courseId)
    .map((course) => ({
      id: course.id,
      label: course.name,
    }))
    .sort((a, b) => a.label.localeCompare(b.label))
})

// The server keeps the old value of an empty field, which would look saved
const isComplete = computed(() => {
  const { name, professor, academicYear } = editForm.value
  return Boolean(name.trim() && professor?.trim() && academicYear)
})

// "Transfer" needs a category and a course; otherwise saving would not move anything
const hasTransferTarget = computed(
  () =>
    Boolean(editForm.value.targetCategory) &&
    Boolean(editForm.value.targetCourseId || String(editForm.value.targetCourse ?? '').trim())
)

const handleEdit = async () => {
  try {
    editLoading.value = true
    // The upload takes a while, and the dialog may show another exam by then
    const form = editForm.value

    // Nothing is saved unless every file is fine
    form.attachments = await uploadAttachments(form.attachments, {
      archive_id: form.id,
    })
    if (hasProblem(form.attachments)) {
      toast.add({
        severity: 'error',
        summary: '更新失敗',
        detail: '有附件未通過，請移除後再儲存',
        life: 5000,
      })
      return
    }

    // Details and an optional move to another course are saved together
    const changes = {
      name: form.name,
      professor: form.professor,
      archive_type: form.type,
      has_answers: form.hasAnswers,
      academic_year: form.academicYear ? form.academicYear.getFullYear() : null,
    }
    // Left alone unless changed here, as another admin may have changed them meanwhile
    const known = attachmentIds(form.knownAttachments)
    if (attachmentIds(form.attachments) !== known) {
      changes.attachment_ids = attachmentIds(form.attachments)
      changes.known_attachment_ids = known
    }
    let transferred = false
    if (form.shouldTransfer && form.targetCategory) {
      if (form.targetCourseId) {
        changes.target_course_id = form.targetCourseId
        transferred = true
      } else if (form.targetCourse) {
        // Moved to the course with this name, created if missing
        changes.target_course_name = form.targetCourse
        changes.target_course_category = form.targetCategory
        transferred = true
      }
    }

    const { data: saved } = await archiveService.updateArchive(form.courseId, form.id, changes)

    trackEvent(EVENTS.EDIT_ARCHIVE, {
      action: 'submit',
      transferred,
      targetCategory: transferred ? form.targetCategory : null,
    })

    props.refresh?.(saved)

    closeDialog()

    const successMessage = transferred ? '考古題已更新並轉移到新課程' : '考古題資訊已更新'

    toast.add({
      severity: 'success',
      summary: '更新成功',
      detail: successMessage,
      life: 3000,
    })
  } catch (error) {
    const changedMeanwhile = error?.response?.status === 409
    notifyError(toast, error, {
      log: 'Update error:',
      summary: '更新失敗',
      detail: changedMeanwhile
        ? '這份考古題的附件已被更改，請重新整理後再編輯'
        : '發生錯誤，請稍後再試',
    })
  } finally {
    editLoading.value = false
  }
}

const searchEditProfessor = (event) => {
  const query = event?.query?.toLowerCase() || ''
  const filteredProfessors = props.professors
    .filter((professor) => professor.name.toLowerCase().includes(query))
    .sort((a, b) => a.name.localeCompare(b.name))

  availableEditProfessors.value = filteredProfessors
}

const onEditProfessorSelect = (event) => {
  if (event.value && typeof event.value === 'object') {
    editForm.value.professor = event.value.name
  }
}

const searchTargetCourse = (event) => {
  const query = event?.query?.toLowerCase() || ''
  const filteredCourses = allAvailableCoursesForTransfer.value
    .filter((course) => course.label.toLowerCase().includes(query))
    .sort((a, b) => a.label.localeCompare(b.label))

  availableCoursesForTransfer.value = filteredCourses
}

const onTargetCourseSelect = (event) => {
  if (event.value && typeof event.value === 'object') {
    editForm.value.targetCourse = event.value.label
    editForm.value.targetCourseId = event.value.id
  } else if (typeof event.value === 'string') {
    // User typed a new course name
    editForm.value.targetCourse = event.value
    editForm.value.targetCourseId = null
  }
}

// Handle direct input of course name
watch(
  () => editForm.value.targetCourse,
  (newValue) => {
    if (typeof newValue === 'string' && newValue) {
      // Check if it's an existing course
      const existingCourse = allAvailableCoursesForTransfer.value.find(
        (course) => course.label === newValue
      )
      if (existingCourse) {
        editForm.value.targetCourseId = existingCourse.id
      } else {
        editForm.value.targetCourseId = null
      }
    }
  }
)

watch(
  () => editForm.value.targetCategory,
  () => {
    editForm.value.targetCourseId = null
    editForm.value.targetCourse = null
    availableCoursesForTransfer.value = allAvailableCoursesForTransfer.value
  }
)
</script>
