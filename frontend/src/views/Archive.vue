<template>
  <div class="h-full">
    <div class="flex h-full relative">
      <!-- Desktop/Tablet Sidebar -->
      <div class="sidebar hidden md:block" :class="{ collapsed: !sidebarVisible }">
        <div class="flex flex-column h-full">
          <!-- Fixed search section -->
          <div class="search-section p-3">
            <div class="relative w-full">
              <i class="pi pi-search absolute left-4 top-1/2 -mt-2 text-500"></i>
              <InputText v-model="searchQuery" placeholder="搜尋課程或考古題" class="w-full pl-6" />
            </div>
          </div>

          <!-- Scrollable content section -->
          <div class="flex-1 overflow-auto p-3 pt-0">
            <CourseSearchResults
              v-if="searchQuery.trim()"
              :courses="foundCourses"
              :archives="foundArchives"
              :hasMore="moreArchivesFound"
              :loading="searchingArchives"
              @select="filterBySubject"
              @select-archive="openFoundArchive"
            />
            <template v-else>
              <MyArchivesMenu
                v-model:expandedKeys="expandedMyArchives"
                @select="openFoundArchive"
                @show-favorites="showFavorites"
              />
              <PanelMenu
                :model="menuItems"
                :expandedKeys="expandedMenuItems"
                @update:expandedKeys="expandedMenuItems = $event"
                class="w-full"
              />
            </template>
          </div>

          <!-- Fixed upload section for desktop -->
          <div v-if="isAuthenticatedRef" class="upload-section p-3">
            <Button
              icon="pi pi-cloud-upload"
              label="上傳考古題"
              severity="success"
              @click="showUploadDialog = true"
              class="w-full"
              size="small"
            />
          </div>
        </div>
      </div>

      <!-- Mobile Drawer -->
      <Drawer
        v-if="isMobile && drawerReady"
        :visible="sidebarVisible"
        @update:visible="sidebarVisible = $event"
        class="mobile-drawer"
        position="left"
        :style="{ width: '300px', maxWidth: '85vw' }"
        :autoFocus="false"
      >
        <template #header>
          <div class="flex justify-content-between align-items-center w-full">
            <span class="font-semibold">選單</span>
          </div>
        </template>
        <div class="flex flex-column h-full">
          <!-- Fixed search section -->
          <div class="search-section pb-3">
            <div class="relative w-full">
              <i class="pi pi-search absolute left-4 top-1/2 -mt-2 text-500"></i>
              <InputText v-model="searchQuery" placeholder="搜尋課程或考古題" class="w-full pl-6" />
            </div>
          </div>

          <!-- Scrollable course selection section -->
          <div class="flex-1 overflow-auto">
            <CourseSearchResults
              v-if="searchQuery.trim()"
              :courses="foundCourses"
              :archives="foundArchives"
              :hasMore="moreArchivesFound"
              :loading="searchingArchives"
              @select="
                (course) => {
                  filterBySubject(course)
                  sidebarVisible = false
                }
              "
              @select-archive="
                (archive) => {
                  openFoundArchive(archive)
                  sidebarVisible = false
                }
              "
            />
            <template v-else>
              <MyArchivesMenu
                v-model:expandedKeys="expandedMyArchives"
                @select="
                  (archive) => {
                    openFoundArchive(archive)
                    sidebarVisible = false
                  }
                "
                @show-favorites="
                  () => {
                    showFavorites()
                    sidebarVisible = false
                  }
                "
              />
              <PanelMenu
                :model="mobileMenuItems"
                :expandedKeys="expandedMenuItems"
                @update:expandedKeys="expandedMenuItems = $event"
                multiple
                class="w-full"
              />
            </template>
          </div>

          <div v-if="isAuthenticatedRef" class="pt-3">
            <Button
              icon="pi pi-cloud-upload"
              label="上傳考古題"
              severity="success"
              @click="openUploadFromDrawer"
              class="w-full"
              size="small"
            />
          </div>
        </div>
      </Drawer>

      <div class="main-content flex-1 h-full overflow-auto">
        <div class="card h-full flex flex-col">
          <div v-if="selectedSubject" class="p-3 subject-header">
            <div class="flex align-items-center gap-2">
              <Tag severity="secondary" class="text-sm">
                {{ getCategoryTag(getCategoryName(getCurrentCategory)) }}
              </Tag>
              <span class="text-xl font-medium flex-1 min-w-0">{{ selectedSubject }}</span>
              <Button
                v-if="push.state.publicKey"
                :icon="courseSubscribed ? 'pi pi-check' : 'pi pi-bell'"
                :label="courseSubscribed ? '已訂閱' : '訂閱'"
                size="small"
                severity="secondary"
                class="flex-none"
                :aria-pressed="courseSubscribed"
                :loading="subscribing"
                @click="toggleSubscription"
              />
              <Button
                v-if="picking || archives.length"
                :icon="picking ? 'pi pi-times' : 'pi pi-download'"
                :label="picking ? '取消' : '批次下載'"
                size="small"
                severity="secondary"
                class="flex-none"
                @click="picking ? stopPicking() : startPicking()"
              />
            </div>
          </div>
          <div
            v-if="selectedSubject && isMobile"
            class="px-3 pt-3"
            :class="{ 'pb-3': !filtersOpen }"
          >
            <Button
              icon="pi pi-filter"
              label="篩選"
              size="small"
              severity="secondary"
              :badge="activeFilterCount ? String(activeFilterCount) : undefined"
              :aria-expanded="filtersOpen"
              @click="filtersOpen = !filtersOpen"
            />
          </div>
          <Toolbar v-if="selectedSubject && (!isMobile || filtersOpen)" class="m-3">
            <template #start>
              <div class="flex flex-wrap gap-3 w-full">
                <Select
                  v-model="filters.year"
                  :options="years"
                  optionLabel="name"
                  optionValue="code"
                  placeholder="選擇年份"
                  class="w-full md:w-14rem"
                  showClear
                  filter
                />
                <Select
                  v-model="filters.professor"
                  :options="professors"
                  optionLabel="name"
                  optionValue="code"
                  placeholder="選擇教授"
                  class="w-full md:w-14rem"
                  showClear
                  filter
                />
                <Select
                  v-model="filters.type"
                  :options="archiveTypes"
                  optionLabel="name"
                  optionValue="code"
                  placeholder="選擇類型"
                  class="w-full md:w-14rem"
                  showClear
                />
                <div class="flex align-items-center">
                  <Checkbox
                    v-model="filters.hasAnswers"
                    :binary="true"
                    inputId="archive-filter-has-answers"
                  />
                  <label for="archive-filter-has-answers" class="ml-2">附解答</label>
                </div>
              </div>
            </template>
          </Toolbar>

          <FavoriteArchives
            v-if="showingFavorites"
            :downloadingId="downloadingId"
            @preview="openFoundArchive"
            @download="downloadFavorite"
            @remove="changeFavorite($event, false)"
          />

          <div v-else-if="loading" class="flex justify-content-center mt-4">
            <ProgressSpinner class="app-progress-spinner" :strokeWidth="8" aria-label="載入中" />
          </div>

          <div v-else class="archive-list">
            <div v-if="selectedSubject">
              <!-- lazy: only expanded years are rendered; courses can have 15+ years -->
              <Accordion
                v-model:value="expandedPanels"
                multiple
                lazy
                class="max-w-[calc(100%-2rem)] mx-auto"
              >
                <AccordionPanel
                  v-for="group in groupedArchives"
                  :key="group.year"
                  :value="group.year.toString()"
                >
                  <AccordionHeader>{{ group.year }} 年</AccordionHeader>
                  <AccordionContent>
                    <div v-if="isMobile" class="flex flex-column gap-2">
                      <div
                        v-for="data in group.list"
                        :key="data.id"
                        class="archive-card"
                        :class="{ picked: picking && pickedIds.has(data.id) }"
                        @click="picking && togglePicked(data.id)"
                      >
                        <div class="flex align-items-center gap-2.5">
                          <!-- A click on the box reaches the card, which does the ticking -->
                          <Checkbox
                            v-if="picking"
                            :modelValue="pickedIds.has(data.id)"
                            :binary="true"
                            :ariaLabel="`選取 ${data.name}`"
                          />
                          <div class="flex-1 min-w-0">
                            <div class="font-semibold break-words">{{ data.name }}</div>
                            <div class="archive-card-details">
                              <span>{{ data.professor }}</span>
                              <Tag
                                :severity="archiveTypeConfig[data.type]?.severity || 'secondary'"
                              >
                                {{ archiveTypeConfig[data.type]?.name || data.type }}
                              </Tag>
                              <Tag v-if="data.hasAnswers" severity="info">附解答</Tag>
                              <Tag v-if="data.attachments.length" severity="secondary">附件</Tag>
                            </div>
                          </div>
                          <template v-if="!picking">
                            <Button
                              icon="pi pi-eye"
                              severity="secondary"
                              aria-label="預覽"
                              @click="previewArchive(data)"
                            />
                            <Button
                              icon="pi pi-download"
                              severity="success"
                              aria-label="下載"
                              :loading="downloadingId === data.id"
                              @click="downloadArchive(data)"
                            />
                            <Button
                              v-if="canEditArchive(data) || canDeleteArchive(data)"
                              icon="pi pi-ellipsis-v"
                              severity="secondary"
                              text
                              class="archive-card-more"
                              aria-label="更多操作"
                              aria-haspopup="menu"
                              @click="openCardMenu($event, data)"
                            />
                          </template>
                        </div>
                      </div>
                    </div>
                    <div v-else class="archive-table">
                      <div class="archive-table-container">
                        <table>
                          <thead>
                            <tr>
                              <th
                                v-for="column in ARCHIVE_COLUMNS"
                                :key="column.label"
                                :style="{ width: column.width }"
                              >
                                <div class="archive-table-header-content">
                                  <span class="archive-table-column-title">{{ column.label }}</span>
                                </div>
                              </th>
                            </tr>
                          </thead>
                          <tbody>
                            <tr v-for="data in group.list" :key="data.id">
                              <td style="width: 10%">
                                <div class="flex align-items-center gap-2.5">
                                  <Checkbox
                                    v-if="picking"
                                    :modelValue="pickedIds.has(data.id)"
                                    :binary="true"
                                    :ariaLabel="`選取 ${data.name}`"
                                    @change="togglePicked(data.id)"
                                  />
                                  {{ data.professor }}
                                </div>
                              </td>
                              <td style="width: 10%">
                                <Tag
                                  :severity="archiveTypeConfig[data.type]?.severity || 'secondary'"
                                >
                                  {{ archiveTypeConfig[data.type]?.name || data.type }}
                                </Tag>
                              </td>
                              <td style="width: 15%">{{ data.name }}</td>
                              <td style="width: 15%">
                                <div class="flex flex-wrap gap-2">
                                  <Tag :severity="data.hasAnswers ? 'info' : 'secondary'">
                                    {{ data.hasAnswers ? '附解答' : '僅題目' }}
                                  </Tag>
                                  <Tag v-if="data.attachments.length" severity="secondary">
                                    附件
                                  </Tag>
                                </div>
                              </td>
                              <td style="width: 10%">
                                <span>{{ formatDownloadCount(data.downloadCount) }}</span>
                              </td>
                              <td style="width: 35%">
                                <div class="flex gap-2.5">
                                  <Button
                                    icon="pi pi-eye"
                                    @click="previewArchive(data)"
                                    size="small"
                                    severity="secondary"
                                    label="預覽"
                                  />
                                  <Button
                                    icon="pi pi-download"
                                    @click="downloadArchive(data)"
                                    size="small"
                                    severity="success"
                                    label="下載"
                                    :loading="downloadingId === data.id"
                                  />
                                  <Button
                                    v-if="canEditArchive(data)"
                                    icon="pi pi-pencil"
                                    @click="openEditDialog(data)"
                                    size="small"
                                    severity="warning"
                                    label="編輯"
                                  />
                                  <Button
                                    v-if="canDeleteArchive(data)"
                                    icon="pi pi-trash"
                                    @click="confirmDelete(data)"
                                    size="small"
                                    severity="danger"
                                    label="刪除"
                                  />
                                </div>
                              </td>
                            </tr>
                          </tbody>
                        </table>
                      </div>
                    </div>
                  </AccordionContent>
                </AccordionPanel>
              </Accordion>
              <div
                v-if="archives.length && !groupedArchives.length"
                class="flex flex-column align-items-center gap-2 py-5 text-500"
              >
                <i class="pi pi-inbox text-4xl"></i>
                <span class="text-sm mt-2">沒有符合條件的考古題</span>
              </div>
              <Menu v-if="isMobile" ref="cardMenu" :model="cardMenuItems" popup />
            </div>
            <div
              v-else
              class="flex flex-column align-items-center justify-content-center h-full"
              style="min-height: calc(100vh - 200px)"
            >
              <i class="pi pi-book text-6xl" style="color: var(--text-secondary)"></i>
              <div class="text-xl font-medium mt-4" style="color: var(--text-secondary)">
                請從左側選單選擇課程
              </div>
              <div class="text-sm mt-2" style="color: var(--text-secondary)">
                選擇課程後即可瀏覽相關考古題
              </div>
            </div>
          </div>

          <div v-if="picking" class="picking-bar">
            <div class="flex align-items-center gap-3">
              <Button
                :label="allPicked ? '取消全選' : '全選'"
                severity="secondary"
                size="small"
                outlined
                :disabled="zipping || !visibleIds.length"
                @click="toggleAllPicked"
              />
              <span>已選 {{ pickedIds.size }} 份</span>
            </div>
            <Button
              icon="pi pi-download"
              :label="zipping ? `下載中 ${zipArrived}/${zipTotal}` : '下載'"
              severity="success"
              size="small"
              :loading="zipping"
              :disabled="!pickedIds.size"
              @click="downloadPicked"
            />
          </div>

          <PdfPreviewModal
            v-if="previewMounted"
            :visible="showPreview"
            @update:visible="showPreview = $event"
            :courseId="selectedCourse"
            :archiveId="selectedArchive?.id"
            :previewUrl="selectedArchive?.previewUrl"
            :title="selectedArchive?.name || ''"
            :academicYear="selectedArchive?.year"
            :archiveType="selectedArchive?.type || ''"
            :courseName="selectedSubject || ''"
            :professorName="selectedArchive?.professor || ''"
            :attachments="selectedArchive?.attachments"
            :favorite="isFavorite(selectedArchive?.id)"
            :loading="previewLoading"
            :error="previewError"
            @hide="closePreview"
            @error="handlePreviewError"
            @download="handlePreviewDownload"
            @download-attachment="downloadAttachment"
            @toggle-favorite="togglePreviewFavorite"
          />

          <UploadArchiveDialog
            v-if="uploadDialogMounted"
            v-model="showUploadDialog"
            :coursesList="coursesList"
            @upload-success="handleUploadSuccess"
          />

          <EditArchiveDialog
            v-if="editDialogMounted"
            v-model:visible="showEditDialog"
            :archive="editingArchive"
            :courseId="selectedCourse"
            :coursesList="coursesList"
            :categoryOptions="categoryOptions"
            :professors="professors"
            :refresh="refreshAfterEdit"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { useToast } from 'primevue/usetoast'
import CourseSearchResults from '../components/CourseSearchResults.vue'
import MyArchivesMenu from '../components/MyArchivesMenu.vue'
import { useBreakpoint } from '../utils/useBreakpoint'
import {
  COURSE_CATEGORIES,
  CATEGORY_OPTIONS,
  ARCHIVE_TYPES,
  getCategoryName,
} from '../constants/archive'
defineOptions({
  name: 'ArchiveView',
})

import { ref, computed, onMounted, watch, inject, onBeforeUnmount, defineAsyncComponent } from 'vue'
import { courseService, archiveService } from '../api'
import { professorsOf } from '../utils/professors'
import { useMountOnce } from '../utils/useMountOnce'
import { useMyArchives } from '../utils/useMyArchives'
import { getCurrentUser, isAuthenticated } from '../utils/auth'
import { trackEvent, EVENTS } from '../utils/analytics'
import { notifyError } from '../utils/notifyError'
import { STORAGE_KEYS, getLocalJson, setLocalJson, removeLocalItem } from '../utils/storage'
import { setIssueContextProvider } from '../utils/issueContext'
import { archiveFileName, saveBytes, startDownload } from '../utils/download'
import { downloadAsZip } from '../utils/zipDownload'
import { keptSharedArchives, takeSharedArchive } from '../utils/sharedArchive'
import { usePush } from '../utils/usePush'
import { requestPushPermission } from '../utils/webPush'

const PdfPreviewModal = defineAsyncComponent(() => import('../components/PdfPreviewModal.vue'))
const UploadArchiveDialog = defineAsyncComponent(
  () => import('../components/UploadArchiveDialog.vue')
)
const EditArchiveDialog = defineAsyncComponent(() => import('../components/EditArchiveDialog.vue'))
const FavoriteArchives = defineAsyncComponent(() => import('../components/FavoriteArchives.vue'))

const toast = useToast()
const confirm = inject('confirm')

const sidebarVisible = inject('sidebarVisible')

const { isMobile } = useBreakpoint()

onBeforeUnmount(() => {
  if (searchDebounceTimer) {
    clearTimeout(searchDebounceTimer)
  }
})

// Auth related data
const isAuthenticatedRef = ref(false)
const userData = ref(null)

const archives = ref([])
const loading = ref(true)
const noFilters = () => ({ year: '', professor: '', type: '', hasAnswers: false })
const filters = ref(noFilters())

// On a phone the filters are folded away behind a button that counts the active ones
const filtersOpen = ref(false)
const activeFilterCount = computed(() => Object.values(filters.value).filter(Boolean).length)

// Track filter changes
watch(
  filters,
  (newFilters, oldFilters) => {
    shouldResetPanels.value = true

    // Only track if at least one filter is active and different from old value
    const hasActiveFilter =
      newFilters.year || newFilters.professor || newFilters.type || newFilters.hasAnswers

    if (hasActiveFilter && oldFilters) {
      const changedFilters = {}
      if (newFilters.year !== oldFilters.year) changedFilters.year = !!newFilters.year
      if (newFilters.professor !== oldFilters.professor)
        changedFilters.professor = !!newFilters.professor
      if (newFilters.type !== oldFilters.type) changedFilters.type = !!newFilters.type
      if (newFilters.hasAnswers !== oldFilters.hasAnswers)
        changedFilters.hasAnswers = newFilters.hasAnswers

      if (Object.keys(changedFilters).length > 0) {
        trackEvent(EVENTS.FILTER_ARCHIVES, {
          activeFilters: {
            year: !!newFilters.year,
            professor: !!newFilters.professor,
            type: !!newFilters.type,
            hasAnswers: newFilters.hasAnswers,
          },
          changedFilters,
        })
      }
    }
  },
  { deep: true }
)

const showPreview = ref(false)
const previewMounted = useMountOnce(showPreview)
const selectedArchive = ref(null)
const selectedSubject = ref(null)
const selectedCourse = ref(null)
const showUploadDialog = ref(false)
const uploadDialogMounted = useMountOnce(showUploadDialog)
const expandedPanels = ref([])
const expandedMenuItems = ref({})
const expandedMyArchives = ref({ favorites: true })
// All favorites are shown in place of a course
const showingFavorites = ref(false)
// Closing the drawer while it is still being added leaves its dim layer on the page, so it
// is only added once it is known whether it starts open
const drawerReady = ref(false)
const shouldResetPanels = ref(true)

const coursesList = ref({
  freshman: [],
  sophomore: [],
  junior: [],
  senior: [],
  graduate: [],
  interdisciplinary: [],
  general: [],
})

// Columns of the per-year archive tables
const ARCHIVE_COLUMNS = [
  { label: '教授', width: '10%' },
  { label: '類型', width: '10%' },
  { label: '考試名稱', width: '15%' },
  { label: '解答', width: '15%' },
  { label: '下載次數', width: '10%' },
  { label: '操作', width: '35%' },
]

// Every exam type shows as a grey tag
const archiveTypeConfig = Object.fromEntries(
  Object.entries(ARCHIVE_TYPES).map(([type, name]) => [type, { name, severity: 'secondary' }])
)

const years = ref([])
const professors = ref([])
const archiveTypes = ref([])

const searchQuery = ref('')

// Track search query changes with debounce
let searchDebounceTimer = null
watch(searchQuery, (newValue) => {
  if (searchDebounceTimer) {
    clearTimeout(searchDebounceTimer)
  }

  if (newValue && newValue.trim().length > 0) {
    searchDebounceTimer = setTimeout(() => {
      trackEvent(EVENTS.SEARCH_COURSE, {
        query: newValue,
        queryLength: newValue.length,
      })
    }, 1000) // 1 second debounce
  }
})

const foundArchives = ref([])
const moreArchivesFound = ref(false)
const searchingArchives = ref(false)
let archiveSearchTimer = null
let archiveSearchRequest = null

function stopArchiveSearch() {
  clearTimeout(archiveSearchTimer)
  archiveSearchRequest?.abort()
}
onBeforeUnmount(stopArchiveSearch)

// The previous results stay until the new ones arrive, so the list does not flicker
watch(searchQuery, (value) => {
  stopArchiveSearch()
  const query = value.trim()
  searchingArchives.value = Boolean(query)
  if (!query) {
    foundArchives.value = []
    moreArchivesFound.value = false
    return
  }
  archiveSearchTimer = setTimeout(() => searchArchives(query), 300)
})

async function searchArchives(query) {
  const request = new AbortController()
  archiveSearchRequest = request
  try {
    const { data } = await courseService.searchArchives(query, { signal: request.signal })
    if (request.signal.aborted) return
    foundArchives.value = data.items
    moreArchivesFound.value = data.has_more
  } catch (error) {
    if (request.signal.aborted) return
    foundArchives.value = []
    moreArchivesFound.value = false
    notifyError(toast, error, {
      log: 'Error searching archives:',
      summary: '搜尋失敗',
      detail: '無法搜尋考古題，請稍後再試',
    })
  } finally {
    if (!request.signal.aborted) searchingArchives.value = false
  }
}

// Describes this page for issue reports; the report dialog asks for it when it opens
function buildIssueContext() {
  const selectedSubjectStored = getLocalJson(STORAGE_KEYS.local.SELECTED_SUBJECT)

  return {
    page: 'archive',
    timestamp: new Date().toISOString(),
    course: {
      id: selectedCourse.value ?? selectedSubjectStored?.id ?? null,
      name: selectedSubject.value ?? selectedSubjectStored?.label ?? null,
    },
    filters: {
      year: filters.value?.year || null,
      professor: filters.value?.professor || null,
      type: filters.value?.type || null,
      hasAnswers: Boolean(filters.value?.hasAnswers),
      searchQuery: searchQuery.value || null,
    },
    preview: {
      open: Boolean(showPreview.value),
      archiveId: selectedArchive.value?.id ?? null,
      name: selectedArchive.value?.name ?? null,
      year: selectedArchive.value?.year ?? null,
      professor: selectedArchive.value?.professor ?? null,
      type: selectedArchive.value?.type ?? null,
      hasAnswers: selectedArchive.value?.hasAnswers ?? null,
    },
  }
}

const unregisterIssueContext = setIssueContextProvider(buildIssueContext)
onBeforeUnmount(unregisterIssueContext)

const menuItems = computed(() => {
  if (!coursesList.value) return []

  return Object.entries(COURSE_CATEGORIES).map(([key, category]) => ({
    key: key,
    label: category.name,
    icon: category.icon,
    items: (coursesList.value[key] || [])
      .map((course) => ({
        label: course.name,
        command: () => filterBySubject({ label: course.name, id: course.id }),
      }))
      .sort((a, b) => a.label.localeCompare(b.label)),
  }))
})

const normalizeSearch = (text) => text.normalize('NFKC').toLowerCase()

// Courses whose name contains every word, then the courses of the exams found
const foundCourses = computed(() => {
  const words = normalizeSearch(searchQuery.value).split(/\s+/).filter(Boolean)
  if (!words.length) return []

  const courses = Object.values(coursesList.value ?? {}).flat()
  const ofArchives = new Set(foundArchives.value.map((archive) => archive.course_id))
  const byName = (a, b) => a.name.localeCompare(b.name)
  const named = courses.filter((course) => {
    const name = normalizeSearch(course.name)
    return words.every((word) => name.includes(word))
  })
  const others = courses.filter((course) => ofArchives.has(course.id) && !named.includes(course))
  return [...named.sort(byName), ...others.sort(byName)].map((course) => ({
    label: course.name,
    id: course.id,
  }))
})

function getCategoryKeyForCourse(courseId) {
  for (const [categoryKey, courses] of Object.entries(coursesList.value)) {
    if (courses.some((course) => course.id === courseId)) {
      return categoryKey
    }
  }
  return null
}

const groupedArchives = computed(() => {
  if (!archives.value) return []

  const filteredArchives = archives.value.filter((archive) => {
    if (filters.value.year && archive.year.toString() !== filters.value.year) return false
    if (filters.value.professor && archive.professor !== filters.value.professor) return false
    if (filters.value.type && archive.type !== filters.value.type) return false
    if (filters.value.hasAnswers && !archive.hasAnswers) return false
    return true
  })

  const groups = {}
  filteredArchives.forEach((archive) => {
    if (!groups[archive.year]) {
      groups[archive.year] = {
        year: archive.year,
        list: [],
      }
    }
    groups[archive.year].list.push(archive)
  })

  Object.values(groups).forEach((group) => {
    group.list.sort((a, b) => {
      // Define exam type priority
      const typePriority = {
        midterm: 1,
        final: 2,
        quiz: 3,
        other: 4,
      }

      const aPriority = typePriority[a.type] || 4
      const bPriority = typePriority[b.type] || 4

      if (aPriority !== bPriority) {
        return aPriority - bPriority
      }

      return a.name.localeCompare(b.name, 'en')
    })
  })

  return Object.values(groups).sort((a, b) => b.year - a.year)
})

// Batch download: `picking` shows the boxes, and what is ticked stays ticked when the
// filters change, so exams can be collected across them
const picking = ref(false)
const pickedIds = ref(new Set())
const zipping = ref(false)
// In files, which are more than the archives when some have attachments
const zipArrived = ref(0)
const zipTotal = ref(0)
let zipAbort = null

const visibleIds = computed(() =>
  groupedArchives.value.flatMap((group) => group.list.map((archive) => archive.id))
)
const allPicked = computed(
  () => visibleIds.value.length > 0 && visibleIds.value.every((id) => pickedIds.value.has(id))
)

function startPicking() {
  picking.value = true
}

function stopPicking() {
  zipAbort?.abort()
  picking.value = false
  pickedIds.value = new Set()
}
onBeforeUnmount(stopPicking)

function togglePicked(id) {
  if (zipping.value) return
  const next = new Set(pickedIds.value)
  if (!next.delete(id)) next.add(id)
  pickedIds.value = next
}

function toggleAllPicked() {
  const next = new Set(pickedIds.value)
  const change = allPicked.value ? (id) => next.delete(id) : (id) => next.add(id)
  visibleIds.value.forEach(change)
  pickedIds.value = next
}

async function downloadPicked() {
  const courseId = selectedCourse.value
  const courseName = selectedSubject.value
  const picked = archives.value.filter((archive) => pickedIds.value.has(archive.id))
  const abort = new AbortController()
  zipAbort = abort
  zipping.value = true
  zipArrived.value = 0
  zipTotal.value = picked.length
  try {
    const { data: links } = await archiveService.getArchiveDownloadLinks(
      courseId,
      picked.map((archive) => archive.id)
    )
    if (abort.signal.aborted) return
    const linksById = new Map(links.map((link) => [link.id, link]))
    const found = picked.filter((archive) => linksById.has(archive.id))
    found.forEach((archive) => incrementDownloadCount(archive.id))

    const files = found.flatMap((archive) => {
      const { url, attachments = [] } = linksById.get(archive.id)
      const name = archiveFileName({ ...archive, courseName })
      const folder = name.replace(/\.pdf$/, '_附件')
      return [
        { archiveId: archive.id, url, name },
        ...attachments.map((file) => ({ archiveId: archive.id, ...file, folder })),
      ]
    })
    zipTotal.value = files.length
    const failed = await downloadAsZip(files, `${courseName}_考古題.zip`, {
      signal: abort.signal,
      onProgress: (arrived) => {
        zipArrived.value = arrived
      },
    })
    const countArchives = (files) => new Set(files.map((file) => file.archiveId)).size
    const withoutPdf = failed.filter((file) => !file.folder)
    const missing = picked.length - found.length + countArchives(withoutPdf)
    const incomplete = countArchives(
      failed.filter(({ archiveId }) => !withoutPdf.some((file) => file.archiveId === archiveId))
    )
    const saved = picked.length - missing
    const problems = [
      incomplete && `其中 ${incomplete} 份的附件不完整`,
      missing && `另外 ${missing} 份無法下載`,
    ].filter(Boolean)
    if (failed.length === files.length) {
      throw new Error('None of the archives could be downloaded')
    }

    trackEvent(EVENTS.DOWNLOAD_ARCHIVES_ZIP, { courseName, count: saved })
    toast.add({
      severity: problems.length ? 'warn' : 'success',
      summary: problems.length ? '部分下載失敗' : '下載成功',
      detail: [`已下載 ${saved} 份考古題`, ...problems].join('，'),
      life: problems.length ? 5000 : 3000,
    })
    stopPicking()
  } catch (error) {
    // Cancelled, or another course was opened
    if (abort.signal.aborted) return
    notifyError(toast, error, {
      log: 'Batch download error:',
      summary: '下載失敗',
      detail: '無法下載選取的考古題，請稍後再試',
    })
  } finally {
    if (zipAbort === abort) {
      zipAbort = null
      zipping.value = false
    }
  }
}

// The button only shows once it is known whether the course is subscribed
const push = usePush()
const subscribing = ref(false)
const courseSubscribed = computed(() => push.isCourseSubscribed(selectedCourse.value))

onMounted(() => {
  push.load().catch((error) => console.error('Failed to load course subscriptions:', error))
})

async function toggleSubscription() {
  const course = { id: selectedCourse.value, name: selectedSubject.value }
  const subscribe = !courseSubscribed.value
  const permission = subscribe && !push.state.preferences ? requestPushPermission() : null
  subscribing.value = true
  try {
    await (subscribe ? push.subscribeCourse(course) : push.unsubscribeCourse(course.id))
  } catch (error) {
    notifyError(toast, error, {
      log: 'Failed to change the course subscription:',
      summary: subscribe ? '訂閱失敗' : '取消訂閱失敗',
      detail: '發生錯誤，請稍後再試',
    })
    return
  } finally {
    subscribing.value = false
  }
  if (permission) await notifyOnThisDevice(permission)
}

// The course stays subscribed either way, for the user's other devices
async function notifyOnThisDevice(permission) {
  try {
    if ((await permission) === 'granted') {
      await push.enableDevice()
      return
    }
  } catch (error) {
    console.error('Failed to enable notifications:', error)
  }
  toast.add({
    severity: 'warn',
    summary: '已訂閱課程',
    detail: '此裝置尚未開啟通知，可至公告中心的「通知設定」開啟',
    life: 5000,
  })
}

// Always take the new list: a rename keeps the count the same but must still show
function showCourseMenu(response) {
  coursesList.value = response.data
}

// Resolves with whether the menu could be loaded
async function fetchCourses() {
  try {
    loading.value = true
    // An old menu in memory shows at once; a newer one replaces it when it arrives
    showCourseMenu(await courseService.listCourses({ onRefresh: showCourseMenu }))
    return true
  } catch (error) {
    notifyError(toast, error, {
      log: 'Error fetching courses:',
      summary: '載入失敗',
      detail: '無法載入課程資料',
    })
    return false
  } finally {
    loading.value = false
  }
}

// The upload dialog offers the menu's courses: bring an old menu up to date when it opens
watch(showUploadDialog, (open) => {
  if (!open) return
  courseService.listCourses({ onRefresh: showCourseMenu }).catch(() => {})
})

function filterBySubject(course) {
  trackEvent(EVENTS.SELECT_COURSE, {
    courseName: course.label,
    courseId: course.id,
  })

  stopPicking()
  showingFavorites.value = false
  selectedSubject.value = course.label
  selectedCourse.value = course.id
  filters.value = noFilters()
  expandedPanels.value = []
  shouldResetPanels.value = true

  const categoryKey = getCategoryKeyForCourse(course.id)
  if (categoryKey) {
    expandedMenuItems.value = { [categoryKey]: true }
    // console.log("Expanding category:", categoryKey, expandedMenuItems.value);
  }

  setLocalJson(STORAGE_KEYS.local.SELECTED_SUBJECT, { label: course.label, id: course.id })

  return fetchArchives()
}

async function openFoundArchive(archive) {
  await filterBySubject({ label: archive.course_name, id: archive.course_id })
  previewListedArchive(archive.course_id, archive.id)
}

const { isFavorite, loadMyArchives, setFavorite, recordView } = useMyArchives()

function showFavorites() {
  stopPicking()
  selectedSubject.value = null
  selectedCourse.value = null
  showingFavorites.value = true
}

async function changeFavorite(archive, favorite) {
  try {
    await setFavorite(archive, favorite)
  } catch (error) {
    notifyError(toast, error, {
      log: 'Favorite error:',
      summary: favorite ? '收藏失敗' : '取消收藏失敗',
      // 409: the user has as many favorites as allowed, and the answer says how many
      detail: error?.response?.status === 409 ? error.response.data.detail : '發生錯誤，請稍後再試',
    })
  }
}

// An exam of the selected course, as the archive search and the favorites have it
function withCourse(archive) {
  return {
    id: archive.id,
    name: archive.name,
    academic_year: archive.year,
    archive_type: archive.type,
    professor: archive.professor,
    course_id: selectedCourse.value,
    course_name: selectedSubject.value,
  }
}

function togglePreviewFavorite() {
  const archive = selectedArchive.value
  if (archive) changeFavorite(withCourse(archive), !isFavorite(archive.id))
}

// Switching courses quickly must not let a slower, older response replace the list
let archivesRequestSeq = 0
let archivesCourseId = null
// True while the newest list request is unanswered
let archivesInFlight = false

function clearArchives() {
  archives.value = []
  years.value = []
  professors.value = []
  archiveTypes.value = []
}

// `receivedAt`: when the server sent the list, which is when its preview links start to age
function toListArchive(archive, receivedAt = Date.now()) {
  return {
    id: archive.id,
    year: archive.academic_year,
    name: archive.name,
    type: archive.archive_type,
    professor: archive.professor,
    hasAnswers: archive.has_answers,
    attachments: archive.attachments ?? [],
    subject: selectedSubject.value,
    isMine: archive.is_mine,
    downloadCount: archive.download_count,
    // Signed for at least an hour; used for the preview while still fresh
    listPreviewUrl: archive.preview_url || '',
    listPreviewAt: receivedAt,
  }
}

// List links stay valid for at least an hour after the list loaded
const LIST_PREVIEW_URL_MAX_AGE_MS = 50 * 60 * 1000

function freshListPreviewUrl(archive) {
  if (!archive.listPreviewUrl) return ''
  return Date.now() - archive.listPreviewAt < LIST_PREVIEW_URL_MAX_AGE_MS
    ? archive.listPreviewUrl
    : ''
}

// Shows `list` and rebuilds the filter options from it
function setArchives(list) {
  archives.value = list
  // Deleted meanwhile
  const ids = new Set(list.map((archive) => archive.id))
  pickedIds.value = new Set([...pickedIds.value].filter((id) => ids.has(id)))

  const uniqueYears = new Set()
  const uniqueTypes = new Set()

  list.forEach((archive) => {
    if (archive.year) uniqueYears.add(archive.year.toString())
    if (archive.type) uniqueTypes.add(archive.type)
  })

  years.value = Array.from(uniqueYears)
    .sort((a, b) => b - a)
    .map((year) => ({
      name: year,
      code: year,
    }))

  professors.value = professorsOf(list).map((professor) => ({
    name: professor,
    code: professor,
  }))

  archiveTypes.value = Array.from(uniqueTypes)
    .sort()
    .map((type) => ({
      name: archiveTypeConfig[type]?.name || type,
      code: type,
    }))
}

// `pendingRequest` lets a request already started for this course be used instead of a new one
async function fetchArchives(pendingRequest = null) {
  const requestId = ++archivesRequestSeq
  archivesInFlight = true
  const courseId = selectedCourse.value
  // The last list this user received for the course shows at once; the newer one
  // replaces it when it arrives
  const cached = courseService.peekCourseArchives(courseId)
  if (cached) {
    archivesCourseId = courseId
    setArchives(cached.data.map((archive) => toListArchive(archive, cached.receivedAt)))
  }
  try {
    loading.value = !cached
    const response = await (pendingRequest ?? courseService.getCourseArchives(courseId))
    if (requestId !== archivesRequestSeq) return
    archivesCourseId = courseId
    setArchives(response.data.map((archive) => toListArchive(archive, response.receivedAt)))
  } catch (error) {
    if (requestId !== archivesRequestSeq) return
    // Never leave another course's archives under this course's title
    if (archivesCourseId !== courseId) {
      archivesCourseId = null
      clearArchives()
    }
    notifyError(toast, error, {
      log: 'Error fetching archives:',
      summary: '載入失敗',
      detail: '無法載入考古題資料',
    })
  } finally {
    if (requestId === archivesRequestSeq) {
      loading.value = false
      archivesInFlight = false
    }
  }
}

// Applies an upload, edit or delete to the list shown, without reloading it. A list
// request still unanswered may have been served before the change and would
// overwrite it, so then the list is asked for again instead. The same goes for a course
// whose list failed to load: there is nothing to apply the change to.
function changeArchivesLocally(update) {
  // The user went on to the favorites meanwhile
  if (!selectedCourse.value) return
  shouldResetPanels.value = true
  if (archivesInFlight || archivesCourseId !== selectedCourse.value) {
    fetchArchives()
    return
  }
  setArchives(update(archives.value))
}

const downloadingId = ref(null)

// The download link request is what counts a download, so count it here instead of
// reloading the whole list
function incrementDownloadCount(archiveId) {
  const archive = archives.value.find((item) => item.id === archiveId)
  if (archive) {
    archive.downloadCount = (archive.downloadCount ?? 0) + 1
  }
  if (selectedArchive.value?.id === archiveId) {
    selectedArchive.value = {
      ...selectedArchive.value,
      downloadCount: (selectedArchive.value.downloadCount ?? 0) + 1,
    }
  }
}

function trackArchiveDownload(archive, courseName, source) {
  trackEvent(EVENTS.DOWNLOAD_ARCHIVE, {
    archiveName: archive.name,
    year: archive.year,
    professor: archive.professor,
    type: archive.type,
    courseName,
    source,
  })
}

// The user may close the preview or switch courses meanwhile, so everything is
// read once up front instead of from live state.
async function downloadArchiveFile(
  archive,
  source,
  { id: courseId, name: courseName } = { id: selectedCourse.value, name: selectedSubject.value }
) {
  const fileName = archiveFileName({ ...archive, courseName })
  // The link counts the download and makes the browser save the file itself, with
  // its own progress, instead of the page holding the whole PDF first
  const { data } = await archiveService.getArchiveDownloadUrl(courseId, archive.id)
  startDownload(data.url)

  trackArchiveDownload(archive, courseName, source)
  toast.add({
    severity: 'success',
    summary: '開始下載',
    detail: `正在下載 ${fileName}`,
    life: 3000,
  })

  if (selectedCourse.value === courseId) {
    incrementDownloadCount(archive.id)
  }
}

// The preview already holds the PDF: save those bytes instead of downloading it again
async function saveArchiveFromPreview(archive, getPdfBytes) {
  const courseId = selectedCourse.value
  const courseName = selectedSubject.value
  const bytes = await getPdfBytes().catch(() => null)
  if (!bytes) return false

  const fileName = archiveFileName({ ...archive, courseName })
  saveBytes(bytes, fileName)

  trackArchiveDownload(archive, courseName, 'preview-modal')
  toast.add({
    severity: 'success',
    summary: '下載成功',
    detail: `已下載 ${fileName}`,
    life: 3000,
  })

  // Asking for the link is what counts a download; the link itself is not needed
  archiveService
    .getArchiveDownloadUrl(courseId, archive.id)
    .then(() => {
      if (selectedCourse.value === courseId) incrementDownloadCount(archive.id)
    })
    .catch((error) => console.error('Failed to count the download:', error))
  return true
}

function showDownloadError(error) {
  notifyError(toast, error, {
    log: 'Download error:',
    summary: '下載失敗',
    detail: '無法取得下載連結',
  })
}

async function downloadArchive(archive, source = 'archive-list', course = undefined) {
  try {
    downloadingId.value = archive.id
    await downloadArchiveFile(archive, source, course)
  } catch (error) {
    showDownloadError(error)
  } finally {
    if (downloadingId.value === archive.id) {
      downloadingId.value = null
    }
  }
}

function downloadFavorite(favorite) {
  downloadArchive(
    { ...favorite, year: favorite.academic_year, type: favorite.archive_type },
    'favorites',
    { id: favorite.course_id, name: favorite.course_name }
  )
}

const previewLoading = ref(false)
const previewError = ref(false)

function trackPreview(archive) {
  recordView(withCourse(archive))
  trackEvent(EVENTS.PREVIEW_ARCHIVE, {
    archiveName: archive.name,
    year: archive.year,
    professor: archive.professor,
    type: archive.type,
    courseName: selectedSubject.value,
  })
}

// `useListUrl: false` asks for a new link, e.g. when the list's link failed to load
async function previewArchive(archive, { useListUrl = true } = {}) {
  previewError.value = false
  showPreview.value = true

  // The list already holds a signed link: open the PDF without another request
  const listUrl = useListUrl ? freshListPreviewUrl(archive) : ''
  if (listUrl) {
    previewLoading.value = false
    selectedArchive.value = { ...archive, previewUrl: listUrl, previewFromList: true }
    trackPreview(archive)
    return
  }

  try {
    previewLoading.value = true
    // Set before the request so "下載" still works when the preview link fails
    selectedArchive.value = { ...archive, previewUrl: '', previewFromList: false }

    const { data } = await archiveService.getArchivePreviewUrl(selectedCourse.value, archive.id)

    // The user may have closed this preview or opened another one meanwhile
    if (selectedArchive.value?.id !== archive.id) return
    selectedArchive.value = {
      ...selectedArchive.value,
      previewUrl: data.url,
    }

    if (useListUrl) trackPreview(archive)
  } catch (error) {
    if (selectedArchive.value?.id !== archive.id) return
    previewError.value = true
    notifyError(toast, error, {
      log: 'Preview error:',
      summary: '預覽失敗',
      detail: '無法取得預覽連結',
    })
  } finally {
    // An older request finishing must not hide the spinner of the current one
    if (!selectedArchive.value || selectedArchive.value.id === archive.id) {
      previewLoading.value = false
    }
  }
}

function handlePreviewError() {
  // pdf.js may report one failure twice; a new link is already on its way
  if (previewLoading.value) return
  const archive = selectedArchive.value
  // The list's link may have expired (e.g. the computer slept): get a new one once
  if (archive?.previewFromList) {
    previewArchive(archive, { useListUrl: false })
    return
  }
  previewError.value = true
}

function closePreview() {
  showPreview.value = false
  selectedArchive.value = null
  previewError.value = false
}

const categoryOptions = CATEGORY_OPTIONS

watch(
  () => groupedArchives.value,
  (newGroups) => {
    if (!newGroups.length) {
      // Clear expanded panels if no groups available
      expandedPanels.value = []
      shouldResetPanels.value = true
      return
    }

    const availableYears = newGroups.map((group) => group.year.toString())
    const preservedPanels = expandedPanels.value.filter((year) => availableYears.includes(year))

    if (shouldResetPanels.value) {
      // Default to expanding the most recent three years when reset is requested
      expandedPanels.value = newGroups.slice(0, 3).map((group) => group.year.toString())
    } else {
      expandedPanels.value = preservedPanels
    }

    shouldResetPanels.value = false
  },
  { immediate: true }
)

const isAdmin = ref(false)
const showEditDialog = ref(false)
const editDialogMounted = useMountOnce(showEditDialog)
const editingArchive = ref(null)

const canDeleteArchive = (archive) => {
  const currentUser = getCurrentUser()
  if (!currentUser) return false

  return isAdmin.value || Boolean(archive.isMine)
}

const canEditArchive = () => {
  return isAdmin.value
}

// Editing and deleting on a phone: one menu, opened from the card it is for
const cardMenu = ref(null)
const cardMenuArchive = ref(null)
const cardMenuItems = computed(() => {
  const archive = cardMenuArchive.value
  if (!archive) return []
  return [
    {
      label: '編輯',
      icon: 'pi pi-pencil',
      visible: canEditArchive(archive),
      command: () => openEditDialog(archive),
    },
    {
      label: '刪除',
      icon: 'pi pi-trash',
      class: 'card-menu-delete',
      visible: canDeleteArchive(archive),
      command: () => confirmDelete(archive),
    },
  ]
})

const openCardMenu = (event, archive) => {
  cardMenuArchive.value = archive
  cardMenu.value.toggle(event)
}

const confirmDelete = (archive) => {
  confirm.require({
    message: '確定要刪除此考古題嗎？',
    header: '刪除確認',
    icon: 'pi pi-exclamation-triangle',
    rejectClass: 'p-button-secondary p-button-outlined',
    acceptClass: 'p-button-danger',
    rejectLabel: '取消',
    acceptLabel: '刪除',
    accept: () => {
      deleteArchive(archive)
    },
  })
}

const deleteArchive = async (archive) => {
  const courseId = selectedCourse.value
  try {
    await archiveService.deleteArchive(courseId, archive.id)

    trackEvent(EVENTS.DELETE_ARCHIVE, {
      archiveName: archive.name,
      year: archive.year,
      professor: archive.professor,
      type: archive.type,
      courseName: selectedSubject.value,
    })

    // The archive is gone; no need to reload the whole list
    if (selectedCourse.value === courseId) {
      changeArchivesLocally((list) => list.filter((item) => item.id !== archive.id))
    }
    loadMyArchives()
    toast.add({
      severity: 'success',
      summary: '刪除成功',
      detail: '考古題已成功刪除',
      life: 3000,
    })
  } catch (error) {
    notifyError(toast, error, {
      log: 'Delete error:',
      summary: '刪除失敗',
      detail: '發生錯誤，請稍後再試',
    })
  }
}

const openEditDialog = (archive) => {
  editingArchive.value = archive

  trackEvent(EVENTS.EDIT_ARCHIVE, {
    action: 'open-dialog',
    archiveName: archive.name,
    year: archive.year,
  })

  showEditDialog.value = true
}

// The course of an upload or an edit joins the menu if it is not there yet (it may
// be new, also when someone else created it since the menu loaded)
function addCourseToList(course) {
  const list = coursesList.value[course.category] || []
  if (list.some((item) => item.id === course.id)) return
  // The menu kept in memory lacks it too
  courseService.forgetCourses()
  coursesList.value = {
    ...coursesList.value,
    [course.category]: [...list, { id: course.id, name: course.name }],
  }
}

// `result` is the saved archive with the course it is now in
function refreshAfterEdit(result) {
  loadMyArchives()
  addCourseToList(result.course)
  if (result.course.id === selectedCourse.value) {
    changeArchivesLocally((list) =>
      list.map((item) => (item.id === result.id ? toListArchive(result) : item))
    )
  } else {
    // Moved to another course
    changeArchivesLocally((list) => list.filter((item) => item.id !== result.id))
  }
}

onMounted(async () => {
  const user = getCurrentUser()
  isAdmin.value = user?.is_admin || false
  checkAuthentication()

  const shared = takeSharedArchive()
  const subjectData = shared
    ? { id: shared.courseId }
    : getLocalJson(STORAGE_KEYS.local.SELECTED_SUBJECT)
  // Ask for the saved course's archives together with the course list; they are only
  // used once the list confirms the course still exists
  const savedArchivesRequest = subjectData?.id
    ? courseService.getCourseArchives(subjectData.id)
    : null
  savedArchivesRequest?.catch(() => {})
  loadMyArchives()

  // On a phone the course drawer covers the page, so keep it closed when a saved course
  // is about to be shown; it opens again if that course turns out to be gone
  const closedDrawerForSavedCourse = isMobile.value && Boolean(subjectData?.id)
  if (closedDrawerForSavedCourse) {
    sidebarVisible.value = false
  }
  drawerReady.value = true

  const coursesLoaded = await fetchCourses()
  // Opened something from the favorites while the courses were still loading
  if (selectedCourse.value || showingFavorites.value) return
  if (!coursesLoaded) {
    // Nothing is known about the course, so it stays saved for the next visit
    if (closedDrawerForSavedCourse) sidebarVisible.value = true
    return
  }

  if (shared) {
    await openSharedArchive(shared, savedArchivesRequest)
  } else if (subjectData) {
    try {
      // Verify the course still exists in the current course list
      const courseExists = Object.values(coursesList.value).some((category) =>
        category.some((course) => course.id === subjectData.id && course.name === subjectData.label)
      )

      if (courseExists) {
        selectedSubject.value = subjectData.label
        selectedCourse.value = subjectData.id

        const categoryKey = getCategoryKeyForCourse(subjectData.id)
        if (categoryKey) {
          expandedMenuItems.value = { [categoryKey]: true }
        }

        await fetchArchives(savedArchivesRequest)
      } else {
        removeLocalItem(STORAGE_KEYS.local.SELECTED_SUBJECT)
        if (closedDrawerForSavedCourse) sidebarVisible.value = true
      }
    } catch (error) {
      console.error('Error parsing saved subject:', error)
      removeLocalItem(STORAGE_KEYS.local.SELECTED_SUBJECT)
      if (closedDrawerForSavedCourse) sidebarVisible.value = true
    }
  }
})

// A notification of a new exam was clicked while this page is open
watch(keptSharedArchives, async () => {
  if (!isAuthenticated()) return
  const shared = takeSharedArchive()
  if (!shared) return
  stopPicking()
  filters.value = noFilters()
  if (await fetchCourses()) await openSharedArchive(shared)
})

async function openSharedArchive({ courseId, archiveId }, archivesRequest) {
  const course = Object.values(coursesList.value)
    .flat()
    .find((item) => item.id === courseId)
  if (course) {
    showingFavorites.value = false
    if (isMobile.value) sidebarVisible.value = false
    selectedSubject.value = course.name
    selectedCourse.value = course.id
    setLocalJson(STORAGE_KEYS.local.SELECTED_SUBJECT, { label: course.name, id: course.id })
    expandedMenuItems.value = { [getCategoryKeyForCourse(course.id)]: true }
    await fetchArchives(archivesRequest)
    previewListedArchive(courseId, archiveId)
    return
  }
  if (isMobile.value) sidebarVisible.value = true
  notifyArchiveMissing()
}

// Once the course's list was asked for
function previewListedArchive(courseId, archiveId) {
  // Another course was opened meanwhile, or the list failed to load, which was reported
  if (archivesCourseId !== courseId || selectedCourse.value !== courseId) return
  const archive = archives.value.find((item) => item.id === archiveId)
  if (archive) previewArchive(archive)
  else {
    notifyArchiveMissing()
    loadMyArchives()
  }
}

function notifyArchiveMissing() {
  toast.add({
    severity: 'warn',
    summary: '找不到考古題',
    detail: '這份考古題可能已被移動或刪除',
    life: 5000,
  })
}

// `result` holds the new archive and its course, so nothing has to be reloaded
function handleUploadSuccess(result) {
  trackEvent(EVENTS.UPLOAD_ARCHIVE, {
    courseName: selectedSubject.value,
  })

  addCourseToList(result.course)
  if (result.course.id === selectedCourse.value) {
    changeArchivesLocally((list) => [toListArchive(result.archive), ...list])
  }
}

function getCategoryTag(categoryLabel) {
  const category = Object.values(COURSE_CATEGORIES).find((cat) => cat.name === categoryLabel)
  return category?.tag || categoryLabel
}

function formatDownloadCount(count) {
  if (count === 0 || count === null || count === undefined) {
    return '0'
  }
  return count.toString()
}

async function downloadAttachment(attachment) {
  try {
    const { data } = await archiveService.getAttachmentDownloadUrl(
      selectedCourse.value,
      selectedArchive.value.id,
      attachment.id
    )
    startDownload(data.url)
  } catch (error) {
    showDownloadError(error)
  }
}

async function handlePreviewDownload(onComplete, getPdfBytes) {
  const archive = selectedArchive.value
  if (!archive) {
    onComplete()
    return
  }

  try {
    const saved = getPdfBytes ? await saveArchiveFromPreview({ ...archive }, getPdfBytes) : false
    // Without a loaded PDF (e.g. the preview failed) let the browser download it
    if (!saved) await downloadArchiveFile({ ...archive }, 'preview-modal')
  } catch (error) {
    showDownloadError(error)
  } finally {
    onComplete()
  }
}

const getCurrentCategory = computed(() => {
  if (!selectedCourse.value) return ''

  for (const [category, courses] of Object.entries(coursesList.value)) {
    const course = courses.find((c) => c.id === selectedCourse.value)
    if (course) return category
  }
  return ''
})

const checkAuthentication = () => {
  isAuthenticatedRef.value = isAuthenticated()
  if (isAuthenticatedRef.value) {
    const user = getCurrentUser()
    if (user) {
      userData.value = user
    } else {
      isAuthenticatedRef.value = false
      userData.value = null
    }
  } else {
    isAuthenticatedRef.value = false
    userData.value = null
  }
}

function openUploadFromDrawer() {
  sidebarVisible.value = false
  showUploadDialog.value = true
}

const mobileMenuItems = computed(() => {
  return menuItems.value.map((item) => ({
    ...item,
    items: item.items?.map((subItem) => ({
      ...subItem,
      command: () => {
        subItem.command()
        sidebarVisible.value = false
      },
    })),
  }))
})
</script>

<style scoped>
.card {
  position: relative;
  z-index: 1;
  background-color: var(--bg-primary);
}

:deep(.p-accordioncontent),
:deep(.p-accordioncontent-wrapper),
:deep(.p-accordioncontent-content) {
  width: 100%;
  max-width: 100%;
  min-width: 0;
  overflow-x: hidden;
}

.sidebar {
  width: 300px;
  min-width: 0;
  background: var(--bg-primary);
  border: 1px solid var(--border-color);
  transition: width 0.2s ease-in-out;
  overflow: hidden;
  position: relative;
  z-index: 1;
  height: calc(100% - 0.25rem);
  margin-left: 0.25rem;
  margin-bottom: 0.25rem;
  display: flex;
  flex-direction: column;
  box-shadow: none;
}

.upload-section {
  flex-shrink: 0;
  border-top: 1px solid var(--border-color);
}

.sidebar .flex-column {
  width: 100%;
  opacity: 1;
  white-space: nowrap;
  height: 100%;
  transition: opacity 0.2s ease-in-out;
  display: flex;
  flex-direction: column;
}

.sidebar .search-section {
  flex-shrink: 0;
}

.sidebar.collapsed {
  width: 0;
  min-width: 0;
  margin-left: 0;
  margin-bottom: 0;
  height: 100%;
  border-right: none;
}

.sidebar.collapsed .flex-column {
  opacity: 0;
  pointer-events: none;
}

.main-content {
  flex: 1 1 0%;
  min-width: 0;
  background: var(--bg-primary);
  height: 100%;
  display: flex;
  flex-direction: column;
}

/* Only the list scrolls: the course, its filters and the download bar stay in view.
   On a very low screen the list keeps a usable height and the page scrolls instead */
.archive-list {
  flex: 1 0 12rem;
  height: 0;
  overflow-y: auto;
}

.subject-header {
  border-bottom: 1px solid var(--border-color);
  background: var(--bg-primary);
  position: relative;
  z-index: 1;
}

/* Mobile sidebar specific styles */
.mobile-drawer {
  display: none;
}

@media (max-width: 768px) {
  .mobile-drawer {
    display: block;
  }
}

/* On a phone each archive is a card instead of a table row */
.archive-card {
  border: 1px solid var(--p-content-border-color);
  border-radius: 10px;
  padding: 0.75rem;
}

.archive-card.picked {
  border-color: var(--p-primary-color);
  background: color-mix(in srgb, var(--p-primary-color) 10%, transparent);
}

.archive-card-more.p-button {
  width: 2rem;
  margin-right: -0.5rem;
}

.archive-card-details {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  margin-top: 0.25rem;
  font-size: 0.875rem;
  color: var(--text-secondary);
}

.picking-bar {
  position: sticky;
  bottom: 0;
  z-index: 5;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin-top: auto;
  padding: 0.75rem 1rem;
  background: var(--p-content-background);
  border-top: 1px solid var(--p-content-border-color);
}

/* Per-year archive tables, styled like the PrimeVue DataTable they replace */
.archive-table {
  position: relative;
  display: block;
  line-height: var(--p-typography-line-height);
}

.archive-table-container {
  overflow: auto;
}

.archive-table table {
  border-spacing: 0;
  border-collapse: separate;
  width: 100%;
}

.archive-table th {
  padding: 0.5rem 0.875rem;
  background: var(--p-content-background);
  border-color: light-dark(var(--p-content-border-color), var(--p-surface-800));
  border-style: solid;
  border-width: 0 0 1px 0;
  color: var(--p-content-color);
  font-weight: normal;
  text-align: start;
}

.archive-table-header-content {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.archive-table-column-title {
  font-weight: 600;
  font-size: var(--p-typography-font-size);
  vertical-align: middle;
}

.archive-table tbody > tr {
  background: var(--p-content-background);
  color: var(--p-content-color);
}

.archive-table td {
  text-align: start;
  border-color: light-dark(var(--p-content-border-color), var(--p-surface-800));
  border-style: solid;
  border-width: 0 0 1px 0;
  padding: 0.5rem 0.875rem;
  font-size: var(--p-typography-font-size);
}

/* Ensure proper mobile responsiveness */
@media (max-width: 768px) {
  .main-content {
    width: 100%;
  }

  /* Dialog font size adjustments for mobile */
  :deep(.p-dialog .p-dialog-content) {
    font-size: 0.875rem;
  }

  :deep(.p-dialog .p-dialog-header) {
    font-size: 1rem;
  }

  :deep(.p-dialog label) {
    font-size: 0.875rem;
  }

  :deep(.p-dialog .p-inputtext) {
    font-size: 0.875rem;
  }

  :deep(.p-dialog .p-button) {
    font-size: 0.875rem;
    padding: 0.5rem 0.75rem;
  }

  :deep(.p-dialog .p-dropdown-label),
  :deep(.p-dialog .p-autocomplete-input),
  :deep(.p-dialog .p-calendar-input) {
    font-size: 0.875rem;
  }

  :deep(.p-dialog .p-checkbox-label) {
    font-size: 0.875rem;
  }

  :deep(.p-tag) {
    font-size: 0.625rem;
    padding: 0.125rem 0.375rem;
    white-space: nowrap;
  }

  /* Make table container scrollable on mobile */
  :deep(.p-accordion-content) {
    padding: 0.5rem;
    overflow-x: auto;
  }

  /* Accordion adjustments for mobile */
  :deep(.p-accordion .p-accordion-header) {
    font-size: 0.875rem;
  }

  :deep(.p-accordion .p-accordion-content) {
    padding: 0.5rem;
  }
}

/* Desktop table overflow handling */
@media (min-width: 769px) {
  .archive-table {
    width: 100%;
    max-width: 100%;
  }

  .archive-table-container {
    width: 100%;
    max-width: 100%;
    overflow-x: auto;
  }

  .archive-table table {
    min-width: 800px;
    width: 100%;
  }

  .archive-table th,
  .archive-table td {
    white-space: nowrap;
  }

  .archive-table .p-button {
    white-space: nowrap;
  }

  :deep(.p-tag) {
    white-space: nowrap;
  }

  /* Make accordion content scrollable on desktop too */
  :deep(.p-accordion-content) {
    overflow-x: auto;
  }

  /* Ensure buttons don't wrap on desktop */
  .archive-table .flex.gap-2\.5 {
    flex-wrap: nowrap;
    gap: 0.5rem;
  }
}

/* Search section styles */
.search-section {
  flex-shrink: 0;
}

/* Scrollable content styles */
.sidebar :deep(.search-results) {
  white-space: nowrap;
  overflow: hidden;
}

.sidebar :deep(.search-results .p-button) {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sidebar :deep(.p-panelmenu) {
  white-space: nowrap;
}

.sidebar :deep(.p-panelmenu .p-panelmenu-content) {
  overflow: hidden;
}
</style>
