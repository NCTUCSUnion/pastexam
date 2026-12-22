<template>
  <Dialog
    :visible="visible"
    @update:visible="visible = $event"
    :modal="true"
    :draggable="false"
    :closeOnEscape="false"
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
        >
          <template #item="{ item }">
            <div>{{ item.name }}</div>
          </template>
        </AutoComplete>
      </div>

      <div class="flex flex-column gap-2 mt-3">
        <label>考試年份</label>
        <DatePicker
          v-model="editForm.academicYear"
          @update:modelValue="(val) => (editForm.academicYear = val)"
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
          :options="[
            { name: '期中考', value: 'midterm' },
            { name: '期末考', value: 'final' },
            { name: '小考', value: 'quiz' },
            { name: '其他', value: 'other' },
          ]"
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
          >
            <template #item="{ item }">
              <div>{{ item.label }}</div>
            </template>
          </AutoComplete>
        </div>
      </div>
    </div>
    <div class="flex pt-6 justify-end gap-2.5">
      <Button label="取消" icon="pi pi-times" severity="secondary" @click="closeDialog" />
      <Button
        :label="editForm.shouldTransfer ? '儲存並轉移' : '儲存'"
        :icon="editForm.shouldTransfer ? 'pi pi-arrow-right-arrow-left' : 'pi pi-check'"
        severity="success"
        @click="handleEdit"
        :loading="editLoading"
        :disabled="editForm.shouldTransfer && !hasTransferTarget"
      />
    </div>
  </Dialog>
</template>

<script setup>
import { ref, computed, watch, inject } from 'vue'
import { archiveService } from '../api'
import { trackEvent, EVENTS } from '../utils/analytics'
import { isUnauthorizedError } from '../utils/http'

// Admin-only, so it is loaded on demand together with its DatePicker and AutoComplete
const visible = defineModel('visible', { type: Boolean, default: false })

const props = defineProps({
  archive: { type: Object, default: null },
  courseId: { type: [Number, String], default: null },
  coursesList: { type: Object, required: true },
  categoryOptions: { type: Array, required: true },
  // Professors of the current course, as { name, code }
  professors: { type: Array, default: () => [] },
  // Reloads the page data after a save; awaited before the dialog closes
  refresh: { type: Function, default: null },
})

const toast = inject('toast')

const emptyForm = () => ({
  id: null,
  name: '',
  professor: '',
  type: '',
  hasAnswers: false,
  academicYear: null,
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
    name: archive.name,
    professor: archive.professor,
    type: archive.type,
    hasAnswers: archive.hasAnswers,
    academicYear: archive.year ? new Date(parseInt(archive.year), 0, 1) : null,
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
    .filter((course) => course.id !== props.courseId)
    .map((course) => ({
      id: course.id,
      label: course.name,
    }))
    .sort((a, b) => a.label.localeCompare(b.label))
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
    const courseId = props.courseId

    await archiveService.updateArchive(courseId, editForm.value.id, {
      name: editForm.value.name,
      professor: editForm.value.professor,
      archive_type: editForm.value.type,
      has_answers: editForm.value.hasAnswers,
      academic_year: editForm.value.academicYear ? editForm.value.academicYear.getFullYear() : null,
    })

    let transferred = false
    if (editForm.value.shouldTransfer && editForm.value.targetCategory) {
      if (editForm.value.targetCourseId) {
        // Transfer to existing course
        await archiveService.updateArchiveCourse(
          courseId,
          editForm.value.id,
          editForm.value.targetCourseId
        )
        transferred = true
      } else if (editForm.value.targetCourse) {
        // Transfer to new course (create if not exists)
        await archiveService.updateArchiveCourseByCategoryAndName(
          courseId,
          editForm.value.id,
          editForm.value.targetCourse,
          editForm.value.targetCategory
        )
        transferred = true
      }
    }

    trackEvent(EVENTS.EDIT_ARCHIVE, {
      action: 'submit',
      transferred,
      targetCategory: transferred ? editForm.value.targetCategory : null,
    })

    await props.refresh?.({ transferred })

    closeDialog()

    const successMessage = transferred ? '考古題已更新並轉移到新課程' : '考古題資訊已更新'

    toast.add({
      severity: 'success',
      summary: '更新成功',
      detail: successMessage,
      life: 3000,
    })
  } catch (error) {
    console.error('Update error:', error)
    if (isUnauthorizedError(error)) {
      return
    }
    toast.add({
      severity: 'error',
      summary: '更新失敗',
      detail: '發生錯誤，請稍後再試',
      life: 3000,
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
