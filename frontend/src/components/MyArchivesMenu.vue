<template>
  <PanelMenu
    v-if="blocks.length"
    :model="blocks"
    :expandedKeys="expandedKeys"
    @update:expandedKeys="emit('update:expandedKeys', $event)"
    :pt="{
      itemLabel: { class: 'hidden' },
      itemContent: { class: 'min-w-0' },
      itemLink: { class: 'min-w-0' },
    }"
    class="w-full mb-2"
  >
    <!-- Takes the place of the plain label, which stays as the name for screen readers -->
    <template #itemicon="{ item }">
      <span class="block min-w-0 text-sm">
        <template v-if="item.archive">
          <span class="block truncate">{{ item.archive.course_name }}</span>
          <small class="block truncate" style="color: var(--text-secondary)">{{
            describe(item.archive)
          }}</small>
        </template>
        <span v-else style="color: var(--p-primary-color)">{{ item.label }}</span>
      </span>
    </template>
  </PanelMenu>
</template>

<script setup>
// The favorites and the exams previewed last, above the course menu
// (desktop sidebar and phone drawer)
import { computed } from 'vue'
import { getArchiveTypeName } from '../constants/archive'
import { useMyArchives } from '../utils/useMyArchives'

defineProps({
  expandedKeys: { type: Object, required: true },
})

const emit = defineEmits(['update:expandedKeys', 'select', 'show-favorites'])

const { state } = useMyArchives()

const describe = (archive) =>
  `${archive.academic_year} ${getArchiveTypeName(archive.archive_type)} · ${archive.professor} · ${archive.name}`

const toItem = (archive) => ({
  label: `${archive.course_name} ${describe(archive)}`,
  archive,
  command: () => emit('select', archive),
})

const blocks = computed(() => {
  const { items, ids } = state.favorites
  const favorites = items.map(toItem)
  if (ids.length > items.length) {
    favorites.push({ label: '查看全部', command: () => emit('show-favorites') })
  }
  return [
    { key: 'favorites', label: '收藏', icon: 'pi pi-fw pi-star', items: favorites },
    {
      key: 'recent',
      label: '最近看過',
      icon: 'pi pi-fw pi-history',
      items: state.recent.map(toItem),
    },
  ].filter((block) => block.items.length)
})
</script>
