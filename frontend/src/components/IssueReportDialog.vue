<template>
  <Dialog
    :visible="visible"
    @update:visible="visible = $event"
    :modal="true"
    :draggable="false"
    :closeOnEscape="true"
    :style="{ width: '700px', maxWidth: '90vw' }"
    class="issue-report-dialog"
    :pt="{ root: { 'aria-label': '問題回報', 'aria-labelledby': null } }"
  >
    <template #header>
      <div class="flex align-items-center gap-2.5">
        <i class="pi pi-comments text-2xl" />
        <div class="text-xl leading-tight font-semibold">問題回報</div>
      </div>
    </template>
    <div class="w-full">
      <div class="field">
        <label for="issue-type" class="font-semibold">問題類型</label>
        <Select
          id="issue-type"
          v-model="type"
          :options="issueTypes"
          optionLabel="label"
          optionValue="value"
          placeholder="選擇問題類型"
          class="w-full mt-2"
        />
      </div>

      <template v-if="type === MISSING_EXAM">
        <div class="field mt-3">
          <label for="missing-course" class="font-semibold">課程名稱</label>
          <InputText
            id="missing-course"
            v-model="course"
            placeholder="例如：作業系統"
            class="w-full mt-2"
            :maxlength="50"
          />
        </div>
        <div class="field mt-3">
          <label for="missing-professor" class="font-semibold">授課教授</label>
          <InputText
            id="missing-professor"
            v-model="professor"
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
              v-model="year"
              placeholder="例如：2024"
              class="w-full mt-2"
              :maxlength="20"
            />
          </div>
          <div class="field">
            <label for="missing-type" class="font-semibold">考試類型 (選填)</label>
            <Select
              id="missing-type"
              v-model="examType"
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
            v-model="description"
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
            v-model="title"
            placeholder="簡短描述遇到的問題"
            class="w-full mt-2"
            :maxlength="100"
          />
          <small class="text-gray-500">{{ title.length }}/100</small>
        </div>

        <div class="field mt-3">
          <label for="issue-description" class="font-semibold">詳細描述</label>
          <Textarea
            id="issue-description"
            v-model="description"
            placeholder="請詳細描述遇到的問題，包括：&#10;1. 操作步驟&#10;2. 預期結果&#10;3. 實際結果"
            class="w-full mt-2"
            rows="8"
            :maxlength="2000"
          />
          <small class="text-gray-500">{{ description.length }}/2000</small>
        </div>
      </template>

      <div class="field mt-3">
        <label for="user-info" class="font-semibold">聯絡方式 (選填)</label>
        <InputText
          id="user-info"
          v-model="contact"
          placeholder="Email 或其他聯絡方式，方便我們回覆"
          class="w-full mt-2"
        />
      </div>

      <div class="flex justify-between gap-3 mt-4">
        <Button
          label="取消"
          icon="pi pi-times"
          severity="secondary"
          outlined
          @click="$emit('cancel')"
          class="flex-1"
        />
        <Button
          label="提交到 GitHub"
          icon="pi pi-external-link"
          @click="$emit('submit')"
          :disabled="!canSubmit"
          class="flex-1"
        />
      </div>

      <div class="mt-3 p-3 bg-blue-50 border-round text-sm">
        <div class="flex align-items-center">
          <i class="pi pi-info-circle text-blue-600 mr-2"></i>
          <span class="text-blue-800">
            點擊「提交到 GitHub」將會跳轉到 GitHub 頁面，您可以在那裡完成問題提交
          </span>
        </div>
      </div>
    </div>
  </Dialog>
</template>

<script setup>
import { ARCHIVE_TYPE_OPTIONS } from '../constants/archive'
import { MISSING_EXAM } from '../utils/missingExam'

// Markup of the Navbar issue report dialog; the form state and submit logic stay in Navbar.
// Kept separate so its form components are only downloaded when someone opens it.
const visible = defineModel('visible', { type: Boolean, default: false })
const type = defineModel('type', { type: String, default: '' })
const title = defineModel('title', { type: String, default: '' })
const description = defineModel('description', { type: String, default: '' })
const contact = defineModel('contact', { type: String, default: '' })
const course = defineModel('course', { type: String, default: '' })
const professor = defineModel('professor', { type: String, default: '' })
const year = defineModel('year', { type: String, default: '' })
const examType = defineModel('examType', { type: String, default: '' })

defineProps({
  issueTypes: { type: Array, required: true },
  canSubmit: { type: Boolean, default: false },
})

defineEmits(['cancel', 'submit'])
</script>

<style scoped>
:deep(.p-inputtext) {
  width: 100%;
}
</style>
