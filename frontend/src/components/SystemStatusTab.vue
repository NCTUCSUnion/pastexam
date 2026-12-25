<template>
  <div>
    <div class="flex justify-content-between align-items-center mb-3">
      <div class="status-heading">目前狀態</div>
      <Button
        label="重新檢查"
        icon="pi pi-refresh"
        severity="secondary"
        size="small"
        :loading="checking"
        @click="check"
      />
    </div>

    <div v-if="loading && !status" class="flex justify-content-center mt-4">
      <ProgressSpinner class="app-progress-spinner" :strokeWidth="8" aria-label="載入中" />
    </div>
    <div
      v-else-if="!status"
      class="flex flex-column align-items-center gap-2 py-5 text-500"
      role="alert"
    >
      <i class="pi pi-exclamation-circle text-4xl"></i>
      <span class="text-sm mt-2">無法載入系統狀態，請稍後再試</span>
      <Button label="重試" icon="pi pi-refresh" size="small" text @click="load" />
    </div>
    <template v-else>
      <DataTable :value="status.items" scrollable>
        <Column header="項目">
          <template #body="{ data }">{{ ITEMS[data.item] ?? data.item }}</template>
        </Column>
        <Column header="狀態">
          <template #body="{ data }">
            <Tag v-if="data.status" :severity="STATUSES[data.status].severity" class="text-sm">
              {{ STATUSES[data.status].name }}
            </Tag>
            <template v-else>—</template>
          </template>
        </Column>
        <Column header="近 30 天">
          <template #body="{ data }">
            <span class="days" role="img" :aria-label="describeDays(data.days)">
              <i v-for="(good, index) in data.days" :key="index" :class="dayClass(good)"></i>
            </span>
          </template>
        </Column>
        <Column header="說明">
          <template #body="{ data }">{{ describeItem(data) }}</template>
        </Column>
        <Column header="上次檢查">
          <template #body="{ data }">
            {{ data.checked_at ? formatTimeOfDay(data.checked_at) : '—' }}
          </template>
        </Column>
      </DataTable>

      <div class="status-heading mt-5 mb-3">最近異常</div>
      <DataTable :value="status.incidents" scrollable>
        <template #empty>無</template>
        <Column header="開始時間">
          <template #body="{ data }">{{ formatFullMinute(data.started_at) }}</template>
        </Column>
        <Column header="項目">
          <template #body="{ data }">{{ ITEMS[data.item] ?? data.item }}</template>
        </Column>
        <Column header="狀況">
          <template #body="{ data }">{{ STATUSES[data.status].name }}</template>
        </Column>
        <Column header="持續時間">
          <template #body="{ data }">{{ describeDuration(data) }}</template>
        </Column>
      </DataTable>
    </template>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import { useToast } from 'primevue/usetoast'
import { checkSystem, getSystemStatus } from '../api'
import { notifyError } from '../utils/notifyError'
import { formatFullMinute, formatTimeOfDay } from '../utils/taiwanTime'

const props = defineProps({
  // Whether the tab is shown; it stays mounted behind the others
  active: { type: Boolean, default: true },
})

const ITEMS = {
  nycu_login: 'NYCU 登入',
  google_login: 'Google 登入',
  database: '資料庫',
  storage: '檔案儲存',
  upload_processing: '上傳處理',
  virus_scan: '病毒掃描',
  backup: '備份',
}

const STATUSES = {
  ok: { name: '正常', severity: 'success' },
  unreachable: { name: '無法連線', severity: 'danger' },
  error: { name: '異常', severity: 'danger' },
  disabled: { name: '未啟用', severity: 'secondary' },
}

const toast = useToast()

const status = ref(null)
const loading = ref(false)
const checking = ref(false)

async function load() {
  loading.value = true
  try {
    status.value = (await getSystemStatus()).data
  } catch (error) {
    notifyError(toast, error, {
      log: '載入系統狀態失敗:',
      summary: '錯誤',
      detail: '載入系統狀態失敗',
    })
  } finally {
    loading.value = false
  }
}

async function check() {
  checking.value = true
  try {
    status.value = (await checkSystem()).data
  } catch (error) {
    notifyError(toast, error, {
      log: '檢查系統狀態失敗:',
      summary: '檢查失敗',
      detail: error?.response?.status === 429 ? '檢查次數過多，請稍後再試' : '發生錯誤，請稍後再試',
    })
  } finally {
    checking.value = false
  }
}

watch(
  () => props.active,
  (active) => {
    if (active) load()
  },
  { immediate: true }
)

function describeItem({ status: state, detail, since }) {
  if (!detail) return '—'
  return state === 'unreachable' && since ? `${formatTimeOfDay(since)} 起${detail}` : detail
}

const dayClass = (good) => (good === null ? 'unknown' : good ? 'good' : 'bad')

const describeDays = (days) => {
  const bad = days.filter((good) => good === false).length
  return bad ? `${bad} 天有異常` : '沒有異常'
}

function describeDuration({ started_at: start, ended_at: end }) {
  if (!end) return '尚未恢復'
  const minutes = Math.max(1, Math.round((new Date(end) - new Date(start)) / 60_000))
  if (minutes < 60) return `${minutes} 分鐘`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return minutes % 60 ? `${hours} 小時 ${minutes % 60} 分鐘` : `${hours} 小時`
  return hours % 24 ? `${Math.floor(hours / 24)} 天 ${hours % 24} 小時` : `${hours / 24} 天`
}
</script>

<style scoped>
.status-heading {
  font-weight: 600;
  font-size: 1.05rem;
}

.days {
  display: inline-flex;
  gap: 2px;
  vertical-align: middle;
}

.days i {
  width: 4px;
  height: 18px;
  border-radius: 1px;
}

.days .good {
  background: var(--p-emerald-400);
  opacity: 0.55;
}

.days .bad {
  background: var(--p-red-400);
}

.days .unknown {
  background: var(--text-secondary);
  opacity: 0.3;
}

@media (max-width: 767px) {
  .days {
    gap: 1px;
  }

  .days i {
    width: 2px;
  }

  :deep(.p-datatable-header-cell),
  :deep(.p-datatable-tbody > tr > td) {
    padding-left: 0.5rem;
    padding-right: 0.5rem;
  }
}
</style>
