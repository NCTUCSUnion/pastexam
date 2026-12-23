<template>
  <Dialog
    :visible="visible"
    @update:visible="visible = $event"
    modal
    :draggable="false"
    :style="{ width: '36rem', maxWidth: '95vw' }"
    :autoFocus="false"
    :pt="{ root: { 'aria-label': '通知設定', 'aria-labelledby': null } }"
  >
    <template #header>
      <div class="flex align-items-center gap-2.5">
        <i class="pi pi-cog text-2xl" />
        <div class="text-xl leading-tight font-semibold">通知設定</div>
      </div>
    </template>

    <div v-if="loading" class="flex justify-content-center py-5">
      <ProgressSpinner class="app-progress-spinner" :strokeWidth="8" aria-label="載入中" />
    </div>
    <div v-else class="flex flex-column gap-3">
      <div class="flex align-items-center gap-2.5">
        <ToggleSwitch
          :modelValue="enabled"
          inputId="push-device"
          :disabled="!available"
          @update:modelValue="toggleDevice"
        />
        <label for="push-device" class="font-semibold">在這台裝置接收通知</label>
      </div>
      <Message v-if="notice" severity="warn">{{ notice }}</Message>
      <div
        v-for="{ key, label } in PUSH_TYPES"
        :key="key"
        class="flex align-items-center gap-2.5 pl-8"
        :class="{ 'opacity-60': !enabled }"
      >
        <ToggleSwitch v-model="preferences[key]" :inputId="`push-${key}`" :disabled="!enabled" />
        <label :for="`push-${key}`">{{ label }}</label>
      </div>

      <template v-if="courses.length">
        <Divider class="my-1" />
        <div class="font-semibold">訂閱的課程</div>
        <div class="flex flex-wrap gap-2">
          <Chip
            v-for="course in courses"
            :key="course.id"
            :label="course.name"
            removable
            :pt="{ removeIcon: { role: 'button', 'aria-label': `取消訂閱 ${course.name}` } }"
            @remove="removeCourse(course)"
          />
        </div>
      </template>
    </div>

    <template #footer>
      <Button label="取消" severity="secondary" :disabled="saving" @click="visible = false" />
      <Button
        label="儲存"
        icon="pi pi-check"
        severity="success"
        :loading="saving"
        :disabled="loading || asking"
        @click="save"
      />
    </template>
  </Dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useToast } from 'primevue/usetoast'
import { PUSH_TYPES } from '../constants/push'
import { notifyError } from '../utils/notifyError'
import { usePush } from '../utils/usePush'
import { getPushSupport, requestPushPermission } from '../utils/webPush'

const visible = defineModel('visible', { type: Boolean, default: false })

const toast = useToast()
const push = usePush()

const loading = ref(true)
const saving = ref(false)
// While the browser asks the user for the permission
const asking = ref(false)
const blocked = ref(false)

// Edited here and only applied by 儲存
const enabled = ref(false)
const preferences = ref({})
const courses = ref([])

const available = computed(
  () => getPushSupport() === 'supported' && Boolean(push.state.publicKey) && !asking.value
)

const notice = computed(() => {
  if (blocked.value) return '瀏覽器已封鎖本網站的通知，請至瀏覽器的網站設定改為允許。'
  if (!push.state.publicKey) return '系統目前未啟用推播通知。'
  if (getPushSupport() === 'install') {
    return '請先將網站加入主畫面，再從主畫面開啟並啟用通知。'
  }
  return available.value || asking.value ? '' : '這個瀏覽器不支援推播通知。'
})

async function open() {
  loading.value = true
  blocked.value = false
  try {
    await push.load()
    enabled.value = Boolean(push.state.preferences)
    preferences.value = push.preferencesOrDefault()
    courses.value = [...push.state.courses]
    loading.value = false
  } catch (error) {
    visible.value = false
    notifyError(toast, error, {
      log: 'Failed to load notification settings:',
      summary: '載入失敗',
      detail: '無法載入通知設定，請稍後再試',
    })
  }
}

watch(
  visible,
  (value) => {
    if (value) open()
  },
  { immediate: true }
)

async function toggleDevice(on) {
  enabled.value = on
  blocked.value = false
  if (!on) return
  asking.value = true
  try {
    const permission = await requestPushPermission()
    enabled.value = permission === 'granted'
    blocked.value = permission === 'denied'
  } finally {
    asking.value = false
  }
}

function removeCourse(course) {
  courses.value = courses.value.filter(({ id }) => id !== course.id)
}

async function save() {
  saving.value = true
  try {
    if (enabled.value) {
      await push.enableDevice(preferences.value)
    } else if (push.state.preferences) {
      await push.disableDevice()
    }
    const kept = new Set(courses.value.map(({ id }) => id))
    const removed = push.state.courses.filter(({ id }) => !kept.has(id))
    await Promise.all(removed.map(({ id }) => push.unsubscribeCourse(id)))
    toast.add({
      severity: 'success',
      summary: '儲存成功',
      detail: '通知設定已儲存',
      life: 2500,
    })
    visible.value = false
  } catch (error) {
    notifyError(toast, error, {
      log: 'Failed to save notification settings:',
      summary: '儲存失敗',
      detail: '無法儲存通知設定，請稍後再試',
    })
  } finally {
    saving.value = false
  }
}
</script>
