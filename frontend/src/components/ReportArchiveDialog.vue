<template>
  <Dialog
    v-model:visible="visible"
    modal
    :draggable="false"
    header="回報考古題"
    :style="{ width: '32rem', maxWidth: '90vw' }"
    :autoFocus="false"
  >
    <div style="color: var(--text-secondary)">{{ archiveTitle }}</div>
    <div class="mt-3">
      <label for="report-reason" class="font-semibold">問題類型</label>
      <Select
        v-model="reason"
        inputId="report-reason"
        :options="WRONG_ARCHIVE_REASONS"
        optionLabel="label"
        optionValue="value"
        placeholder="選擇問題類型"
        class="w-full mt-2"
      />
    </div>
    <div class="mt-3">
      <label for="report-description" class="font-semibold">說明</label>
      <Textarea
        id="report-description"
        v-model="description"
        class="w-full mt-2"
        rows="4"
        :maxlength="2000"
      />
    </div>
    <template #footer>
      <Button label="取消" severity="secondary" @click="visible = false" />
      <Button
        label="送出"
        icon="pi pi-send"
        :loading="sending"
        :disabled="!canSend"
        @click="send"
      />
    </template>
  </Dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useToast } from 'primevue/usetoast'
import { reportService } from '../api'
import { WRONG_ARCHIVE, WRONG_ARCHIVE_REASONS } from '../constants/report'
import { trackEvent, EVENTS } from '../utils/analytics'
import { notifyError } from '../utils/notifyError'
import { describeReportError } from '../utils/reportError'

const visible = defineModel('visible', { type: Boolean, default: false })

const props = defineProps({
  archiveId: { type: [Number, String], default: null },
  // Course, year and exam type
  archiveTitle: { type: String, default: '' },
})

const toast = useToast()
const reason = ref(null)
const description = ref('')
const sending = ref(false)

// "Other" says nothing by itself
const canSend = computed(
  () => reason.value && (reason.value !== 'other' || description.value.trim())
)

watch(visible, (open) => {
  if (!open) return
  reason.value = null
  description.value = ''
})

async function send() {
  sending.value = true
  try {
    await reportService.createReport({
      type: WRONG_ARCHIVE,
      archive_id: props.archiveId,
      reason: reason.value,
      description: description.value,
    })
    trackEvent(EVENTS.SUBMIT_ISSUE_REPORT, { type: WRONG_ARCHIVE })
    visible.value = false
    toast.add({
      severity: 'success',
      summary: '回報已送出',
      detail: '處理結果會顯示在問題回報的「我的回報」',
      life: 4000,
    })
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
