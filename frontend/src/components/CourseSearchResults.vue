<template>
  <div class="search-results">
    <div v-if="loading && !courses.length && !archives.length" class="p-3 text-center text-500">
      <i class="pi pi-spin pi-spinner text-2xl"></i>
    </div>
    <div v-else-if="!courses.length && !archives.length" class="p-3 text-center text-500">
      <i class="pi pi-search text-2xl mb-2"></i>
      <div>查無搜尋結果</div>
    </div>
    <div v-if="courses.length" class="mb-2">
      <div class="search-heading">課程</div>
      <div class="flex flex-col gap-1">
        <Button
          v-for="course in courses"
          :key="course.id"
          class="p-button-text search-result-btn text-color"
          @click="emit('select', course)"
        >
          <span class="ellipsis">{{ course.label }}</span>
        </Button>
      </div>
    </div>
    <div v-if="archives.length">
      <div class="search-heading">考古題</div>
      <div class="flex flex-col gap-1">
        <Button
          v-for="archive in archives"
          :key="archive.id"
          class="p-button-text search-result-btn text-color"
          @click="emit('select-archive', archive)"
        >
          <span class="min-w-0">
            <span class="block ellipsis">{{ archive.course_name }}</span>
            <small class="block" style="color: var(--text-secondary)">
              {{ archive.academic_year }} {{ getArchiveTypeName(archive.archive_type) }} ·
              {{ archive.professor }} · {{ archive.name }}
            </small>
          </span>
        </Button>
      </div>
      <small v-if="hasMore" class="block px-2 pt-2" style="color: var(--text-secondary)">
        僅顯示前 {{ archives.length }} 份
      </small>
    </div>
  </div>
</template>

<script setup>
// What matches the archive search: courses, and single exams of any course
// (desktop sidebar and phone drawer)
import { getArchiveTypeName } from '../constants/archive'

defineProps({
  // { id, label }
  courses: { type: Array, required: true },
  archives: { type: Array, default: () => [] },
  hasMore: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
})

const emit = defineEmits(['select', 'select-archive'])
</script>

<style scoped>
.search-results {
  padding: 0.5rem;
}

.search-heading {
  margin-bottom: 0.25rem;
  font-size: 0.875rem;
  color: var(--text-secondary);
}

.ellipsis {
  max-width: 100%;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.search-result-btn {
  width: 100%;
  justify-content: flex-start;
  text-align: left;
  padding: 0.5rem;
  border-radius: 4px;
}
</style>
