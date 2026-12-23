<template>
  <section>
    <header class="flex align-items-center justify-between gap-3">
      <span>附件（選填）</span>
      <Button
        label="新增附件"
        icon="pi pi-plus"
        severity="secondary"
        size="small"
        :disabled="disabled"
        @click="input.click()"
      />
    </header>
    <!-- No accept: phones grey out files whose extension they do not know -->
    <input ref="input" type="file" multiple hidden aria-label="選擇附件" @change="onPick" />
    <AttachmentList v-if="files.length" :files="files" class="mt-2">
      <template #action="{ file }">
        <Button
          icon="pi pi-times"
          severity="secondary"
          size="small"
          text
          rounded
          :disabled="disabled"
          :aria-label="`移除 ${file.name}`"
          @click="files = files.filter((other) => other !== file)"
        />
      </template>
    </AttachmentList>
  </section>
</template>

<script setup>
import { ref } from 'vue'
import { useToast } from 'primevue/usetoast'
import { checkAttachments } from '../utils/attachments'
import AttachmentList from './AttachmentList.vue'

// Files picked here, and attachments that are on the server already ({ id, name, size })
const files = defineModel({ type: Array, required: true })
defineProps({ disabled: { type: Boolean, default: false } })

const toast = useToast()
const input = ref(null)

function onPick(event) {
  const { accepted, problems } = checkAttachments(files.value, [...event.target.files])
  // Otherwise picking the same file again would not count as a change
  event.target.value = ''
  if (accepted.length) files.value = [...files.value, ...accepted]
  if (problems.length) {
    toast.add({
      severity: 'warn',
      summary: '有檔案無法加入',
      detail: problems.join('；'),
      life: 5000,
    })
  }
}
</script>
