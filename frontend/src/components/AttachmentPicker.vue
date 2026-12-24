<template>
  <section>
    <header class="flex align-items-center justify-between gap-3">
      <div class="flex align-items-center gap-2">
        <span>附件</span>
        <small v-if="problems" class="attachment-problems">
          <i class="pi pi-exclamation-circle"></i>
          {{ files.length }} 個，{{ problems }} 個未通過
        </small>
        <small v-else-if="files.length" class="attachment-count">{{ files.length }} 個</small>
      </div>
      <Button
        :label="files.length ? '管理附件' : '新增附件'"
        :icon="files.length ? 'pi pi-list' : 'pi pi-plus'"
        severity="secondary"
        size="small"
        class="flex-none"
        :disabled="disabled"
        @click="files.length ? (managing = true) : input.click()"
      />
    </header>
    <!-- No accept: phones grey out files whose extension they do not know -->
    <input ref="input" type="file" multiple hidden aria-label="選擇附件" @change="onPick" />

    <Dialog
      v-model:visible="managing"
      :modal="true"
      :draggable="false"
      :style="{ width: '520px', maxWidth: '90vw' }"
      :autoFocus="false"
      :pt="{
        root: { 'aria-label': '附件', 'aria-labelledby': null },
        content: { style: 'padding-bottom: 0' },
        footer: { style: 'padding-top: 1rem' },
      }"
    >
      <template #header>
        <div class="flex align-items-center gap-2.5">
          <span class="text-xl leading-tight font-semibold">附件</span>
          <small class="attachment-count">{{ files.length }} 個</small>
        </div>
      </template>
      <AttachmentList :files="files">
        <template #action="{ file }">
          <Button
            icon="pi pi-times"
            severity="secondary"
            size="small"
            text
            rounded
            :aria-label="`移除 ${file.name}`"
            @click="files = files.filter((other) => other !== file)"
          />
        </template>
      </AttachmentList>
      <template #footer>
        <Button
          label="新增附件"
          icon="pi pi-plus"
          severity="secondary"
          class="mr-auto"
          @click="input.click()"
        />
        <Button label="完成" icon="pi pi-check" @click="managing = false" />
      </template>
    </Dialog>
  </section>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useToast } from 'primevue/usetoast'
import { checkAttachments } from '../utils/attachments'
import AttachmentList from './AttachmentList.vue'

// Files picked here, attachments that are on the server already ({ id, name, size }) and
// files the server refused ({ name, size, problem })
const files = defineModel({ type: Array, required: true })
defineProps({ disabled: { type: Boolean, default: false } })

const toast = useToast()
const input = ref(null)
const managing = ref(false)
const problems = computed(() => files.value.filter((file) => file.problem).length)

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

<style scoped>
.attachment-count {
  color: var(--p-text-muted-color);
}

.attachment-problems {
  color: var(--p-red-400);
}

.attachment-problems i {
  font-size: inherit;
  vertical-align: -0.05em;
}
</style>
