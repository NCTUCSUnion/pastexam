<template>
  <div class="search-results">
    <div v-if="categories.length === 0" class="p-3 text-center text-500">
      <i class="pi pi-search text-2xl mb-2"></i>
      <div>查無搜尋結果</div>
    </div>
    <div v-for="category in categories" :key="category.label" class="mb-2">
      <div class="text-sm mb-1" style="color: var(--text-secondary)">
        {{ category.label }}
      </div>
      <div class="flex flex-col gap-1">
        <Button
          v-for="course in category.items"
          :key="course.label"
          class="p-button-text search-result-btn text-color"
          @click="emit('select', { label: course.label, id: course.id })"
        >
          <span class="ellipsis">{{ course.label }}</span>
        </Button>
      </div>
    </div>
  </div>
</template>

<script setup>
// Courses matching the archive search, grouped by category (desktop sidebar and phone drawer)
defineProps({
  categories: {
    type: Array,
    required: true,
  },
})

const emit = defineEmits(['select'])
</script>

<style scoped>
.search-results {
  padding: 0.5rem;
}

.ellipsis {
  display: inline-block;
  max-width: 90%;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  vertical-align: middle;
}

.search-result-btn {
  width: 100%;
  justify-content: flex-start;
  text-align: left;
  padding: 0.5rem;
  border-radius: 4px;
}

.search-results .text-sm {
  font-size: 0.875rem;
}
</style>
