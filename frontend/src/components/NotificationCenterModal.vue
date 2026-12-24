<template>
  <div>
    <Dialog
      :visible="visible"
      @update:visible="handleVisibility"
      modal
      :style="{ width: '700px', maxWidth: '95vw' }"
      :draggable="false"
      :blockScroll="true"
      :pt="{ root: { 'aria-label': '公告中心', 'aria-labelledby': null } }"
    >
      <template #header>
        <div class="flex align-items-center gap-2.5">
          <i class="pi pi-bell text-2xl" />
          <div class="text-xl leading-tight font-semibold">公告中心</div>
        </div>
      </template>
      <template #closebutton="{ closeCallback }">
        <Button
          icon="pi pi-cog"
          severity="secondary"
          text
          rounded
          aria-label="通知設定"
          style="width: 2.5rem; height: 2.5rem; padding: 0"
          @click="settingsVisible = true"
        />
        <Button
          icon="pi pi-times"
          severity="secondary"
          text
          rounded
          aria-label="關閉"
          style="width: 2.5rem; height: 2.5rem; padding: 0"
          @click="closeCallback"
        />
      </template>
      <div v-if="loading" class="flex justify-content-center py-5">
        <ProgressSpinner class="app-progress-spinner" :strokeWidth="8" aria-label="載入中" />
      </div>
      <div
        v-else-if="error"
        class="flex flex-column align-items-center gap-2 py-5 text-500"
        role="alert"
      >
        <i class="pi pi-exclamation-circle text-4xl"></i>
        <span class="text-sm mt-2">無法載入公告，請稍後再試</span>
        <Button label="重試" icon="pi pi-refresh" size="small" text @click="emit('retry')" />
      </div>
      <div v-else>
        <div
          v-if="notifications.length === 0"
          class="flex flex-column align-items-center gap-2 py-5 text-500"
        >
          <i class="pi pi-megaphone text-4xl"></i>
          <span class="text-sm mt-2">目前沒有公告</span>
        </div>
        <DataTable
          v-else
          :value="notifications"
          :rows="5"
          paginator
          :rowsPerPageOptions="[5]"
          paginatorTemplate="PrevPageLink NextPageLink"
          class="notification-table"
        >
          <Column field="title" header="標題">
            <template #body="{ data }">
              <span class="font-medium">{{ data.title }}</span>
              <div v-if="isMobile" class="flex align-items-center gap-2 mt-1">
                <Tag :severity="getNotificationTagSeverity(data.severity)" class="text-xs">
                  {{ getNotificationSeverityLabel(data.severity) }}
                </Tag>
                <span class="text-sm text-500">
                  {{ formatDate(data.updated_at || data.created_at) }}
                </span>
              </div>
            </template>
          </Column>
          <Column v-if="!isMobile" field="severity" header="重要程度" style="width: 120px">
            <template #body="{ data }">
              <Tag :severity="getNotificationTagSeverity(data.severity)" class="text-xs">
                {{ getNotificationSeverityLabel(data.severity) }}
              </Tag>
            </template>
          </Column>
          <Column v-if="!isMobile" field="updated_at" header="最近更新" style="width: 140px">
            <template #body="{ data }">
              <span class="text-sm text-500">
                {{ formatDate(data.updated_at || data.created_at) }}
              </span>
            </template>
          </Column>
          <Column header="操作" style="width: 100px">
            <template #body="{ data }">
              <Button
                label="檢視"
                size="small"
                severity="secondary"
                outlined
                @click="openDetail(data)"
              />
            </template>
          </Column>
        </DataTable>
      </div>
    </Dialog>

    <Dialog
      v-if="detailVisible"
      :visible="detailVisible"
      @update:visible="handleDetailVisibility"
      modal
      :style="{ width: '520px', maxWidth: '90vw' }"
      :draggable="false"
      :blockScroll="true"
      :pt="{ root: { 'aria-label': '公告內容', 'aria-labelledby': null } }"
    >
      <template #header>
        <div class="flex align-items-center gap-2.5">
          <i class="pi pi-bell text-2xl" />
          <div class="text-xl leading-tight font-semibold">公告內容</div>
        </div>
      </template>
      <NotificationDetail
        v-if="selectedNotification"
        :notification="selectedNotification"
        scrollable
      />
    </Dialog>

    <NotificationSettingsDialog v-if="settingsMounted" v-model:visible="settingsVisible" />
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import NotificationDetail from './NotificationDetail.vue'
import NotificationSettingsDialog from './NotificationSettingsDialog.vue'
import { formatDate } from '@/utils/time'
import { useBreakpoint } from '@/utils/useBreakpoint'
import { useMountOnce } from '@/utils/useMountOnce'
import {
  getNotificationTagSeverity,
  getNotificationSeverityLabel,
} from '@/utils/notificationSeverity'

const props = defineProps({
  visible: {
    type: Boolean,
    default: false,
  },
  notifications: {
    type: Array,
    default: () => [],
  },
  loading: {
    type: Boolean,
    default: false,
  },
  // Loading failed, so an empty list would wrongly read as "no notices"
  error: {
    type: Boolean,
    default: false,
  },
})

const emit = defineEmits(['update:visible', 'mark-seen', 'retry'])

const { isMobile } = useBreakpoint()

const detailVisible = ref(false)
const selectedNotification = ref(null)
const settingsVisible = ref(false)
const settingsMounted = useMountOnce(settingsVisible)

const handleVisibility = (value) => {
  emit('update:visible', value)
}

const openDetail = (notification) => {
  selectedNotification.value = notification
  detailVisible.value = true
  emit('mark-seen', notification)
}

const handleDetailClose = () => {
  detailVisible.value = false
  selectedNotification.value = null
}

watch(
  () => props.visible,
  (value) => {
    if (!value) {
      handleDetailClose()
      settingsVisible.value = false
    }
  }
)

const handleDetailVisibility = (value) => {
  if (!value) {
    handleDetailClose()
  } else {
    detailVisible.value = true
  }
}
</script>

<style scoped>
:deep(.notification-table) {
  font-size: 0.875rem;
  overflow-x: auto;
}

@media (min-width: 768px) {
  :deep(.notification-table .p-datatable-table) {
    min-width: 640px;
  }
}
</style>
