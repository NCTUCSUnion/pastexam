<template>
  <div class="flex flex-column gap-3">
    <div class="flex justify-content-between align-items-start gap-3">
      <div class="flex flex-column gap-1">
        <span class="text-lg font-semibold">{{ notification.title }}</span>
        <small class="text-500">
          更新於 {{ formatDateTime(notification.updated_at || notification.created_at) }}
        </small>
      </div>
      <Tag :severity="getNotificationTagSeverity(notification.severity)">
        {{ getNotificationSeverityLabel(notification.severity) }}
      </Tag>
    </div>

    <div class="notification-body" :class="{ scrollable }">
      <div class="markdown-content text-sm leading-normal" v-html="renderedBody"></div>
    </div>

    <slot />
  </div>
</template>

<script setup>
// One notice with its title, date, importance and Markdown body; used by the popup that
// announces a new notice and by the notification center's detail dialog
import { computed } from 'vue'
import { renderMarkdown } from '@/utils/markdown'
import { formatDateTime } from '@/utils/time'
import {
  getNotificationTagSeverity,
  getNotificationSeverityLabel,
} from '@/utils/notificationSeverity'

const props = defineProps({
  notification: {
    type: Object,
    required: true,
  },
  // Long notices scroll inside the body instead of growing the dialog
  scrollable: {
    type: Boolean,
    default: false,
  },
})

const renderedBody = computed(() => renderMarkdown(props.notification.body || ''))
</script>

<style scoped>
.notification-body {
  min-height: 120px;
}

.notification-body.scrollable {
  max-height: 55vh;
  overflow-y: auto;
  padding-right: 0.5rem;
}

.notification-body :deep(a) {
  color: var(--primary-color);
  text-decoration: underline;
  word-break: break-word;
}

.notification-body :deep(p) {
  margin: 0 0 0.75rem;
}

.notification-body :deep(p:last-child) {
  margin-bottom: 0;
}

.markdown-content :deep(h1),
.markdown-content :deep(h2),
.markdown-content :deep(h3),
.markdown-content :deep(h4),
.markdown-content :deep(h5),
.markdown-content :deep(h6) {
  margin-top: 1rem;
  margin-bottom: 0.5rem;
  font-weight: 600;
  line-height: 1.25;
}

.markdown-content :deep(h1) {
  font-size: 1.5rem;
}

.markdown-content :deep(h2) {
  font-size: 1.25rem;
}

.markdown-content :deep(h3) {
  font-size: 1.125rem;
}

.markdown-content :deep(ul),
.markdown-content :deep(ol) {
  margin: 0.5rem 0;
  padding-left: 1.5rem;
}

.markdown-content :deep(ul) {
  list-style-type: disc;
}

.markdown-content :deep(ol) {
  list-style-type: decimal;
}

.markdown-content :deep(li) {
  margin: 0.25rem 0;
  display: list-item;
}

.markdown-content :deep(code) {
  background-color: rgba(0, 0, 0, 0.08);
  padding: 0.125rem 0.25rem;
  border-radius: 3px;
  font-family: monospace;
  font-size: 0.9em;
  color: inherit;
}

:global(.dark) .markdown-content :deep(code) {
  background-color: rgba(255, 255, 255, 0.1);
}

.markdown-content :deep(pre) {
  background-color: rgba(0, 0, 0, 0.08);
  padding: 0.75rem;
  border-radius: 6px;
  overflow-x: auto;
  margin: 0.75rem 0;
  color: inherit;
}

:global(.dark) .markdown-content :deep(pre) {
  background-color: rgba(255, 255, 255, 0.1);
}

.markdown-content :deep(pre code) {
  background-color: transparent !important;
  padding: 0;
}

.markdown-content :deep(blockquote) {
  border-left: 4px solid rgba(0, 0, 0, 0.15);
  padding-left: 1rem;
  margin: 0.75rem 0;
  color: inherit;
  opacity: 0.8;
}

:global(.dark) .markdown-content :deep(blockquote) {
  border-left-color: rgba(255, 255, 255, 0.2);
}

.markdown-content :deep(blockquote p) {
  margin: 0;
}

.markdown-content :deep(hr) {
  border: none;
  border-top: 1px solid rgba(0, 0, 0, 0.15);
  margin: 1rem 0;
}

:global(.dark) .markdown-content :deep(hr) {
  border-top-color: rgba(255, 255, 255, 0.2);
}

.markdown-content :deep(table) {
  border-collapse: collapse;
  width: 100%;
  margin: 0.75rem 0;
}

.markdown-content :deep(th),
.markdown-content :deep(td) {
  border: 1px solid rgba(0, 0, 0, 0.15);
  padding: 0.5rem;
  text-align: left;
}

:global(.dark) .markdown-content :deep(th),
:global(.dark) .markdown-content :deep(td) {
  border-color: rgba(255, 255, 255, 0.2);
}

.markdown-content :deep(th) {
  background-color: rgba(0, 0, 0, 0.05);
  font-weight: 600;
}

:global(.dark) .markdown-content :deep(th) {
  background-color: rgba(255, 255, 255, 0.05);
}

.markdown-content :deep(img) {
  max-width: 100%;
  height: auto;
  border-radius: 6px;
  margin: 0.5rem 0;
}
</style>

<style>
/* Dark mode styles - must be in non-scoped style block */
.dark .markdown-content code {
  background-color: rgba(255, 255, 255, 0.1) !important;
}

.dark .markdown-content pre {
  background-color: rgba(255, 255, 255, 0.1) !important;
}

.dark .markdown-content blockquote {
  border-left-color: rgba(255, 255, 255, 0.2) !important;
}

.dark .markdown-content hr {
  border-top-color: rgba(255, 255, 255, 0.2) !important;
}

.dark .markdown-content th,
.dark .markdown-content td {
  border-color: rgba(255, 255, 255, 0.2) !important;
}

.dark .markdown-content th {
  background-color: rgba(255, 255, 255, 0.05) !important;
}
</style>
