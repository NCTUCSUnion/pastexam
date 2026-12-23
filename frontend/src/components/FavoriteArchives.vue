<template>
  <div class="h-full overflow-auto">
    <div v-if="loading" class="flex justify-content-center mt-4">
      <ProgressSpinner class="app-progress-spinner" :strokeWidth="8" aria-label="載入中" />
    </div>
    <div
      v-else-if="!listed"
      class="flex flex-column align-items-center gap-2 py-5 text-500"
      role="alert"
    >
      <i class="pi pi-exclamation-circle text-4xl"></i>
      <span class="text-sm mt-2">無法載入收藏，請稍後再試</span>
      <Button label="重試" icon="pi pi-refresh" size="small" text @click="load" />
    </div>
    <template v-else>
      <div class="favorites-header">
        <i class="pi pi-star"></i>
        收藏
        <span class="text-sm" style="color: var(--text-secondary)">{{ favorites.length }} 份</span>
      </div>
      <div v-if="isMobile" class="px-3">
        <div v-for="data in favorites" :key="data.id" class="favorite-card">
          <div class="flex-1 min-w-0">
            <div class="font-semibold truncate">{{ data.course_name }}</div>
            <small style="color: var(--text-secondary)">
              {{ data.academic_year }} {{ getArchiveTypeName(data.archive_type) }} ·
              {{ data.professor }} · {{ data.name }}
            </small>
          </div>
          <Button
            icon="pi pi-star-fill"
            severity="secondary"
            size="small"
            text
            class="favorite-star"
            aria-label="取消收藏"
            @click="emit('remove', data)"
          />
          <Button
            icon="pi pi-eye"
            severity="secondary"
            size="small"
            aria-label="預覽"
            @click="emit('preview', data)"
          />
          <Button
            icon="pi pi-download"
            severity="success"
            size="small"
            aria-label="下載"
            :loading="downloadingId === data.id"
            @click="emit('download', data)"
          />
        </div>
      </div>
      <DataTable
        v-else-if="favorites.length"
        :value="favorites"
        dataKey="id"
        tableStyle="white-space: nowrap"
        class="px-3"
      >
        <Column>
          <template #body="{ data }">
            <Button
              icon="pi pi-star-fill"
              severity="secondary"
              size="small"
              text
              class="favorite-star"
              aria-label="取消收藏"
              title="取消收藏"
              @click="emit('remove', data)"
            />
          </template>
        </Column>
        <Column field="course_name" header="課程" />
        <Column field="academic_year" header="年份" />
        <Column header="類型">
          <template #body="{ data }">
            <Tag severity="secondary">{{ getArchiveTypeName(data.archive_type) }}</Tag>
          </template>
        </Column>
        <Column field="professor" header="教授" />
        <Column field="name" header="考試名稱" />
        <Column header="操作">
          <template #body="{ data }">
            <div class="flex gap-2">
              <Button
                icon="pi pi-eye"
                label="預覽"
                severity="secondary"
                size="small"
                @click="emit('preview', data)"
              />
              <Button
                icon="pi pi-download"
                label="下載"
                severity="success"
                size="small"
                :loading="downloadingId === data.id"
                @click="emit('download', data)"
              />
            </div>
          </template>
        </Column>
      </DataTable>
    </template>
  </div>
</template>

<script setup>
// All favorites, shown on the archive page in place of a course
import { computed, onMounted, ref } from 'vue'
import { myArchiveService } from '../api'
import { getArchiveTypeName } from '../constants/archive'
import { useBreakpoint } from '../utils/useBreakpoint'
import { useMyArchives } from '../utils/useMyArchives'

defineProps({
  downloadingId: { type: [Number, String], default: null },
})

const emit = defineEmits(['preview', 'download', 'remove'])

const { isMobile } = useBreakpoint()
const { isFavorite, loadMyArchives } = useMyArchives()

const loading = ref(true)
// Null when they could not be loaded
const listed = ref(null)
// One that is removed leaves at once, and is back in its place if that fails
const favorites = computed(() => listed.value?.filter((archive) => isFavorite(archive.id)) ?? [])

async function load() {
  loading.value = true
  try {
    // Both, so favorites added on another device since the page opened are known as such
    const [{ data }] = await Promise.all([myArchiveService.getFavorites(), loadMyArchives()])
    listed.value = data
  } catch (error) {
    console.error('Error loading favorites:', error)
  } finally {
    loading.value = false
  }
}
onMounted(load)
</script>

<style scoped>
.favorites-header {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  padding: 1.1rem 1rem 0.9rem;
  font-size: 1.25rem;
}

.favorite-star.p-button {
  color: #facc15;
}

.favorite-card {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  margin-bottom: 0.6rem;
  padding: 0.7rem 0.75rem;
  border: 1px solid var(--p-content-border-color);
  border-radius: 6px;
}
</style>
