<template>
  <Dialog
    :visible="visible"
    @update:visible="handleVisibility"
    modal
    :style="{ width: '480px', maxWidth: '90vw' }"
    :draggable="false"
    :blockScroll="true"
    :pt="{ root: { 'aria-label': '系統公告', 'aria-labelledby': null } }"
  >
    <template #header>
      <div class="flex align-items-center gap-2.5">
        <i class="pi pi-bell text-2xl" />
        <div class="text-xl leading-tight font-semibold">系統公告</div>
      </div>
    </template>
    <NotificationDetail :notification="notification">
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
    required: true,
  },
})

const emit = defineEmits(['update:visible', 'dismiss', 'open-center'])

const handleVisibility = (value) => {
  emit('update:visible', value)
}

// The store decides whether the next unread notice replaces this one or the popup closes
const handleDismiss = () => {
  emit('dismiss', props.notification)
}

const openCenter = () => {
  emit('open-center')
}
</script>
