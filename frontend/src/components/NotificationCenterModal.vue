<template>
  <div>
    <Dialog
      :visible="visible"
      @update:visible="handleVisibility"
      modal
      :style="{ width: '700px', maxWidth: '95vw' }"
      :draggable="false"
      :blockScroll="true"
      :closeOnEscape="!settingsVisible"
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
        <Accordion v-else v-model:value="openedId" lazy>
          <AccordionPanel v-for="item in notifications" :key="item.id" :value="item.id">
            <AccordionHeader>
              <span class="flex flex-1 align-items-center gap-2.5 min-w-0 mr-3 text-left">
                <Tag
                  :severity="getNotificationTagSeverity(item.severity)"
                  class="flex-none whitespace-nowrap text-xs"
                >
                  {{ getNotificationSeverityLabel(item.severity) }}
                </Tag>
                <span class="flex-1 min-w-0 text-sm font-medium">{{ item.title }}</span>
                <span v-if="!isMobile" class="flex-none text-sm font-normal text-500">
                  {{ formatDate(item.updated_at || item.created_at) }}
                </span>
              </span>
            </AccordionHeader>
            <AccordionContent>
              <NotificationDetail :notification="item" bodyOnly />
            </AccordionContent>
          </AccordionPanel>
        </Accordion>
      </div>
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

const openedId = ref(null)
const settingsVisible = ref(false)
const settingsMounted = useMountOnce(settingsVisible)

const handleVisibility = (value) => {
  emit('update:visible', value)
}

watch(openedId, (id) => {
  const opened = props.notifications.find((item) => item.id === id)
  if (opened) emit('mark-seen', opened)
})

watch(
  () => props.visible,
  (value) => {
    if (!value) {
      openedId.value = null
      settingsVisible.value = false
    }
  }
)
</script>
