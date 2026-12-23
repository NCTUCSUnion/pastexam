<template>
  <ul class="attachment-list">
    <li v-for="file in files" :key="file.id ?? file.name">
      <i v-if="file.problem" class="pi pi-exclamation-circle attachment-problem"></i>
      <i v-else class="pi pi-file"></i>
      <span class="attachment-name">
        {{ file.name }}
        <span v-if="file.problem" class="attachment-problem">{{ file.problem }}</span>
      </span>
      <small>{{ formatFileSize(file.size) }}</small>
      <slot name="action" :file="file" />
    </li>
  </ul>
</template>

<script setup>
import { formatFileSize } from '../utils/fileSize'

defineProps({ files: { type: Array, required: true } })
</script>

<style scoped>
.attachment-list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.attachment-list li {
  display: flex;
  align-items: center;
  gap: 0.625rem;
  min-height: 2.25rem;
}

.attachment-list i {
  color: var(--p-primary-color);
}

.attachment-name {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}

.attachment-list .attachment-problem {
  color: var(--p-red-400);
}

span.attachment-problem {
  display: block;
  margin-bottom: 0.35rem;
  font-size: 0.8125rem;
}

.attachment-list small {
  color: var(--p-text-muted-color);
  white-space: nowrap;
}
</style>
