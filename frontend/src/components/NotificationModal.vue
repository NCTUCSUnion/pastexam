<template>
  <Dialog
    :visible="visible"
    @update:visible="handleVisibility"
    modal
    :style="{ width: '480px', maxWidth: '90vw' }"
    :draggable="false"
    :showHeader="true"
    :blockScroll="true"
    :pt="{ root: { 'aria-label': '系統公告', 'aria-labelledby': null } }"
  >
    <template #header>
      <div class="flex align-items-center gap-2.5">
        <i class="pi pi-bell text-2xl" />
        <div class="text-xl leading-tight font-semibold">系統公告</div>
      </div>
    </template>
    <NotificationDetail v-if="notification" :notification="notification">
      <div class="flex justify-content-between align-items-center">
        <Button
          label="不再顯示"
          severity="secondary"
          outlined
          size="small"
          @click="handleDismiss"
        />
        <Button label="顯示全部" severity="secondary" size="small" @click="openCenter" />
      </div>
    </NotificationDetail>
    <div v-else class="p-3 text-sm text-500 text-center">目前沒有新的公告</div>
  </Dialog>
</template>

<script setup>
import NotificationDetail from './NotificationDetail.vue'

const props = defineProps({
  visible: {
    type: Boolean,
    default: false,
  },
  notification: {
    type: Object,
    default: null,
  },
})

const emit = defineEmits(['update:visible', 'dismiss', 'open-center'])

const handleVisibility = (value) => {
  emit('update:visible', value)
}

// The store decides whether the next unread notice replaces this one or the popup closes
const handleDismiss = () => {
  if (!props.notification?.id) return
  emit('dismiss', props.notification)
}

const openCenter = () => {
  emit('open-center')
}
</script>
