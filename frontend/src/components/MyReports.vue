<template>
  <div v-if="loading" class="flex justify-content-center py-5">
    <ProgressSpinner class="app-progress-spinner" :strokeWidth="8" aria-label="載入中" />
  </div>
  <div
    v-else-if="failed"
    class="flex flex-column align-items-center gap-2 py-5 text-500"
    role="alert"
  >
    <i class="pi pi-exclamation-circle text-4xl"></i>
    <span class="text-sm mt-2">無法載入回報，請稍後再試</span>
    <Button label="重試" icon="pi pi-refresh" size="small" text @click="load" />
  </div>
  <div v-else-if="!reports.length" class="flex flex-column align-items-center gap-2 py-5 text-500">
    <i class="pi pi-inbox text-4xl"></i>
    <span class="text-sm mt-2">目前沒有回報</span>
  </div>
  <ul v-else class="report-list">
    <li v-for="report in reports" :key="report.id">
      <component
        :is="report.handled_at ? 'button' : 'div'"
        class="report-row"
        v-bind="
          report.handled_at ? { type: 'button', 'aria-expanded': opened.has(report.id) } : undefined
        "
        @click="report.handled_at && toggle(report.id)"
      >
        <span class="flex-1 min-w-0">
          <span class="report-title">{{ report.title }}</span>
          <small>{{ getReportReason(report) }} · {{ formatDate(report.created_at) }}</small>
        </span>
        <Tag :severity="report.handled_at ? 'success' : 'warn'" class="flex-none">
          {{ report.handled_at ? '已處理' : '待處理' }}
        </Tag>
        <i
          class="report-arrow pi"
          :class="[
            opened.has(report.id) ? 'pi-chevron-up' : 'pi-chevron-down',
            { invisible: !report.handled_at },
          ]"
        ></i>
      </component>
      <div v-if="opened.has(report.id)" class="report-result">
        <small>處理結果</small>
        <div>{{ report.result }}</div>
      </div>
    </li>
  </ul>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { reportService } from '../api'
import { getReportReason } from '../constants/report'
import { formatDate } from '../utils/time'

const reports = ref([])
const loading = ref(false)
const failed = ref(false)
const opened = ref(new Set())

function toggle(id) {
  if (!opened.value.delete(id)) opened.value.add(id)
}

async function load() {
  loading.value = true
  failed.value = false
  try {
    const { data } = await reportService.getMyReports()
    reports.value = data
  } catch (error) {
    console.error('Error loading reports:', error)
    failed.value = true
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.report-list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.report-list li + li {
  border-top: 1px solid var(--p-content-border-color);
}

.report-row {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  width: 100%;
  padding: 0.85rem 0;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
}

button.report-row {
  cursor: pointer;
}

.report-title {
  display: block;
  overflow: hidden;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.report-list small,
.report-arrow {
  color: var(--text-secondary);
}

.report-arrow {
  flex: none;
  font-size: 0.85rem;
}

.report-result {
  margin-bottom: 0.85rem;
  padding: 0.6rem 0.8rem;
  border-radius: 6px;
  background: var(--p-content-hover-background);
  white-space: pre-line;
  overflow-wrap: anywhere;
}
</style>
