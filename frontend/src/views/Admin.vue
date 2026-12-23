<template>
  <div class="h-full px-2 md:px-4 admin-container">
    <div class="card h-full flex flex-col">
      <Tabs :value="currentTab" class="flex-1" @update:value="handleTabChange">
        <TabList>
          <Tab value="0">課程管理</Tab>
          <Tab value="1">使用者管理</Tab>
          <Tab value="2">公告管理</Tab>
          <Tab value="3">
            待處理事項
            <Badge v-if="pendingCount" :value="pendingCount" severity="danger" class="ml-2" />
          </Tab>
          <Tab value="4">操作紀錄</Tab>
          <Tab value="5">系統狀態</Tab>
        </TabList>
        <TabPanels>
          <TabPanel value="0">
            <div class="p-2 md:p-4">
              <div
                class="flex flex-column md:flex-row justify-content-between align-items-start md:align-items-center mb-4 gap-3"
              >
                <div class="flex flex-column md:flex-row gap-3 w-full md:w-auto">
                  <div class="relative w-full md:w-auto">
                    <i class="pi pi-search search-icon"></i>
                    <InputText v-model="searchQuery" placeholder="搜尋課程" class="w-full pl-6" />
                  </div>
                  <Select
                    v-model="filterCategory"
                    :options="categoryOptions"
                    optionLabel="name"
                    optionValue="value"
                    placeholder="篩選分類"
                    showClear
                    class="w-full md:w-14rem"
                  />
                </div>
                <Button
                  label="新增課程"
                  icon="pi pi-plus"
                  severity="success"
                  @click="openCreateDialog"
                  class="w-full md:w-auto"
                />
              </div>

              <div v-if="coursesLoading" class="flex justify-content-center mt-4">
                <ProgressSpinner
                  class="app-progress-spinner"
                  :strokeWidth="8"
                  aria-label="載入中"
                />
              </div>
              <DataTable
                v-else
                :value="filteredCourses"
                paginator
                :rows="10"
                :rowsPerPageOptions="[5, 10, 15, 25, 50]"
                tableStyle="min-width: 50rem"
                scrollable
                scrollHeight="65vh"
                :multiSortMeta="courseSortMeta"
                sortMode="multiple"
                removableSort
              >
                <Column field="name" header="課程名稱" sortable style="width: 35%"></Column>
                <Column field="category" header="分類" sortable style="width: 25%">
                  <template #body="{ data }">
                    <Tag :severity="getCategorySeverity(data.category)" class="text-sm">
                      {{ getCategoryName(data.category) }}
                    </Tag>
                  </template>
                </Column>
                <Column header="操作" style="width: 18%">
                  <template #body="{ data }">
                    <div class="flex gap-2">
                      <Button
                        icon="pi pi-pencil"
                        severity="warning"
                        size="small"
                        @click="openEditDialog(data)"
                        label="編輯"
                      />
                      <Button
                        icon="pi pi-trash"
                        severity="danger"
                        size="small"
                        @click="confirmDeleteCourse(data)"
                        label="刪除"
                      />
                    </div>
                  </template>
                </Column>
              </DataTable>
            </div>
          </TabPanel>

          <TabPanel value="1">
            <div class="p-2 md:p-4">
              <div
                class="flex flex-column md:flex-row justify-content-between align-items-start md:align-items-center mb-4 gap-3"
              >
                <div class="flex flex-column md:flex-row flex-wrap gap-3 w-full md:w-auto">
                  <div class="relative w-full md:w-auto">
                    <i class="pi pi-search search-icon"></i>
                    <InputText
                      v-model="userSearchQuery"
                      placeholder="搜尋使用者"
                      class="w-full pl-6"
                    />
                  </div>
                  <Select
                    v-model="filterUserType"
                    :options="userTypeFilterOptions"
                    optionLabel="name"
                    optionValue="value"
                    placeholder="篩選角色"
                    showClear
                    class="w-full md:w-10rem"
                  />
                  <Select
                    v-model="filterAccountType"
                    :options="accountTypeFilterOptions"
                    optionLabel="name"
                    optionValue="value"
                    placeholder="篩選帳號類型"
                    showClear
                    class="w-full md:w-12rem"
                  />
                  <Select
                    v-model="filterUserStatus"
                    :options="userStatusFilterOptions"
                    optionLabel="name"
                    optionValue="value"
                    aria-label="篩選狀態"
                    class="w-full md:w-10rem"
                  />
                </div>
                <Button
                  label="新增使用者"
                  icon="pi pi-plus"
                  severity="success"
                  @click="openCreateUserDialog"
                  class="w-full md:w-auto shrink-0"
                />
              </div>

              <!-- Paging, sorting and search are done by the API -->
              <DataTable
                :value="users"
                lazy
                :loading="usersLoading"
                :totalRecords="usersTotal"
                :first="userFirst"
                paginator
                :rows="userRows"
                :rowsPerPageOptions="[5, 10, 15, 25, 50]"
                tableStyle="min-width: 50rem"
                scrollable
                scrollHeight="65vh"
                :multiSortMeta="userSortMeta"
                sortMode="multiple"
                removableSort
                @page="onUserPage"
                @sort="onUserSort"
              >
                <Column field="name" header="使用者名稱" sortable style="width: 15%"></Column>
                <Column field="email" header="電子郵件" sortable style="width: 20%"></Column>
                <Column field="is_admin" header="管理員權限" sortable style="width: 15%">
                  <template #body="{ data }">
                    <Tag :severity="data.is_admin ? 'success' : 'secondary'" class="text-sm">
                      {{ data.is_admin ? '是' : '否' }}
                    </Tag>
                  </template>
                </Column>
                <Column field="is_local" header="帳號類型" sortable style="width: 15%">
                  <template #body="{ data }">
                    <Tag :severity="accountType(data).severity" class="text-sm">
                      {{ accountType(data).label }}
                    </Tag>
                  </template>
                </Column>
                <Column field="last_login" header="最近登入" sortable style="width: 15%">
                  <template #body="{ data }">
                    <span v-if="data.last_login" class="text-sm">
                      {{ formatDateTime(data.last_login) }}
                    </span>
                    <span v-else class="text-sm text-500"> 從未登入 </span>
                  </template>
                </Column>
                <Column header="操作" style="width: 20%">
                  <template #body="{ data }">
                    <div v-if="data.suspended_at" class="flex align-items-center gap-2">
                      <Tag severity="danger" class="text-sm">已停權</Tag>
                      <Button
                        icon="pi pi-replay"
                        severity="success"
                        size="small"
                        @click="confirmRestoreUser(data)"
                        label="恢復"
                      />
                    </div>
                    <div v-else class="flex gap-2">
                      <Button
                        icon="pi pi-pencil"
                        severity="warning"
                        size="small"
                        @click="openEditUserDialog(data)"
                        label="編輯"
                      />
                      <Button
                        icon="pi pi-ban"
                        severity="danger"
                        size="small"
                        @click="confirmDeleteUser(data)"
                        label="停權"
                        :disabled="data.id === currentUserId"
                      />
                    </div>
                  </template>
                </Column>
              </DataTable>
            </div>
          </TabPanel>

          <TabPanel value="2">
            <div class="p-2 md:p-4">
              <div
                class="flex flex-column md:flex-row justify-content-between align-items-start md:align-items-center mb-4 gap-3"
              >
                <div class="flex flex-column md:flex-row gap-3 w-full md:w-auto">
                  <div class="relative w-full md:w-auto">
                    <i class="pi pi-search search-icon"></i>
                    <InputText
                      v-model="notificationSearchQuery"
                      placeholder="搜尋公告"
                      class="w-full pl-6"
                    />
                  </div>
                  <Select
                    v-model="notificationSeverityFilter"
                    :options="notificationSeverityFilterOptions"
                    optionLabel="label"
                    optionValue="value"
                    placeholder="篩選重要程度"
                    showClear
                    class="w-full md:w-14rem"
                  />
                </div>
                <Button
                  label="新增公告"
                  icon="pi pi-plus"
                  severity="success"
                  @click="openNotificationCreateDialog"
                  class="w-full md:w-auto"
                />
              </div>

              <div v-if="notificationsLoading" class="flex justify-content-center mt-4">
                <ProgressSpinner
                  class="app-progress-spinner"
                  :strokeWidth="8"
                  aria-label="載入中"
                />
              </div>
              <DataTable
                v-else
                :value="filteredNotifications"
                paginator
                :rows="10"
                :rowsPerPageOptions="[5, 10, 15, 25, 50]"
                tableStyle="min-width: 50rem"
                scrollable
                scrollHeight="65vh"
                sortMode="multiple"
                :multiSortMeta="notificationSortMeta"
                removableSort
              >
                <Column field="title" header="標題" sortable style="width: 26%"></Column>
                <Column field="severity" header="重要程度" sortable style="width: 12%">
                  <template #body="{ data }">
                    <Tag :severity="getNotificationSeverity(data.severity)">
                      {{ getNotificationSeverityLabel(data.severity) }}
                    </Tag>
                  </template>
                </Column>
                <Column
                  field="is_active"
                  sortField="is_active"
                  header="啟用中"
                  sortable
                  style="width: 12%"
                >
                  <template #body="{ data }">
                    <Tag :severity="data.is_active ? 'success' : 'secondary'">
                      {{ data.is_active ? '啟用中' : '已停用' }}
                    </Tag>
                  </template>
                </Column>
                <Column header="生效中" sortField="effectiveOrder" sortable style="width: 12%">
                  <template #body="{ data }">
                    <Tag :severity="isNotificationEffective(data) ? 'success' : 'secondary'">
                      {{ isNotificationEffective(data) ? '生效中' : '未生效' }}
                    </Tag>
                  </template>
                </Column>
                <Column
                  field="updated_at"
                  sortField="updated_at"
                  header="最近更新"
                  sortable
                  style="width: 18%"
                >
                  <template #body="{ data }">
                    <span class="text-sm text-700">
                      {{ formatNotificationDate(data.updated_at || data.created_at) }}
                    </span>
                  </template>
                </Column>
                <Column header="操作" style="width: 20%">
                  <template #body="{ data }">
                    <div class="flex gap-2">
                      <Button
                        icon="pi pi-pencil"
                        severity="warning"
                        size="small"
                        @click="openNotificationEditDialog(data)"
                        label="編輯"
                      />
                      <Button
                        icon="pi pi-trash"
                        severity="danger"
                        size="small"
                        @click="confirmDeleteNotification(data)"
                        label="刪除"
                      />
                    </div>
                  </template>
                </Column>
              </DataTable>
            </div>
          </TabPanel>

          <TabPanel value="3">
            <ReviewItems
              v-if="currentTab === '3'"
              @pending-count="pendingCount = $event"
              @find-user="showInItsTab('user', $event)"
              @show-downloads="showDownloads"
            />
          </TabPanel>

          <TabPanel value="4">
            <div class="p-2 md:p-4">
              <OperationLogTab
                v-if="logMounted"
                :active="currentTab === '4'"
                :request="logRequest"
                @find="showInItsTab"
              />
            </div>
          </TabPanel>

          <TabPanel value="5">
            <div class="p-2 md:p-4">
              <SystemStatusTab v-if="statusMounted" :active="currentTab === '5'" />
            </div>
          </TabPanel>
        </TabPanels>
      </Tabs>

      <Dialog
        :visible="showCourseDialog"
        @update:visible="showCourseDialog = $event"
        :modal="true"
        :draggable="false"
        :closeOnEscape="false"
        :header="editingCourse ? '編輯課程' : '新增課程'"
        :style="{ width: '450px', maxWidth: '90vw' }"
        :autoFocus="false"
      >
        <div class="flex flex-column gap-4">
          <div class="flex flex-column gap-2">
            <label>課程名稱</label>
            <InputText
              v-model="courseForm.name"
              placeholder="輸入課程名稱"
              class="w-full"
              :invalid="!!courseFormErrors.name"
            />
            <Message v-if="courseFormErrors.name" severity="error" size="small" variant="simple">
              {{ courseFormErrors.name }}
            </Message>
          </div>

          <div class="flex flex-column gap-2">
            <label>分類</label>
            <Select
              v-model="courseForm.category"
              :options="categoryOptions"
              optionLabel="name"
              optionValue="value"
              placeholder="選擇分類"
              class="w-full"
              :invalid="!!courseFormErrors.category"
            />
            <Message
              v-if="courseFormErrors.category"
              severity="error"
              size="small"
              variant="simple"
            >
              {{ courseFormErrors.category }}
            </Message>
          </div>
        </div>

        <div class="flex pt-6 justify-end gap-2.5">
          <Button label="取消" icon="pi pi-times" severity="secondary" @click="closeCourseDialog" />
          <Button
            :label="editingCourse ? '更新' : '新增'"
            :icon="editingCourse ? 'pi pi-check' : 'pi pi-plus'"
            severity="success"
            @click="saveCourse"
            :loading="saveLoading"
          />
        </div>
      </Dialog>

      <Dialog
        :visible="showUserDialog"
        @update:visible="showUserDialog = $event"
        :modal="true"
        :draggable="false"
        :closeOnEscape="false"
        :header="editingUser ? '編輯使用者' : '新增使用者'"
        :style="{ width: '450px', maxWidth: '90vw' }"
        :autoFocus="false"
      >
        <div class="flex flex-column gap-4">
          <div class="flex flex-column gap-2">
            <label>使用者名稱</label>
            <InputText
              v-model="userForm.name"
              placeholder="輸入使用者名稱"
              class="w-full"
              :invalid="!!userFormErrors.name"
            />
            <Message v-if="userFormErrors.name" severity="error" size="small" variant="simple">
              {{ userFormErrors.name }}
            </Message>
          </div>

          <div class="flex flex-column gap-2">
            <label>電子郵件</label>
            <InputText
              v-model="userForm.email"
              placeholder="輸入電子郵件"
              class="w-full"
              :invalid="!!userFormErrors.email"
            />
            <Message v-if="userFormErrors.email" severity="error" size="small" variant="simple">
              {{ userFormErrors.email }}
            </Message>
          </div>

          <div v-if="!editingUser" class="flex flex-column gap-2">
            <label>密碼</label>
            <Password
              v-model="userForm.password"
              placeholder="輸入密碼"
              class="w-full"
              inputClass="w-full"
              :invalid="!!userFormErrors.password"
              toggleMask
              :feedback="false"
            />
            <Message v-if="userFormErrors.password" severity="error" size="small" variant="simple">
              {{ userFormErrors.password }}
            </Message>
          </div>

          <div class="flex align-items-center gap-2">
            <Checkbox v-model="userForm.is_admin" :binary="true" inputId="user-form-is-admin" />
            <label for="user-form-is-admin">管理員權限</label>
          </div>
        </div>

        <div class="flex pt-6 justify-end gap-2.5">
          <Button label="取消" icon="pi pi-times" severity="secondary" @click="closeUserDialog" />
          <Button
            :label="editingUser ? '更新' : '新增'"
            :icon="editingUser ? 'pi pi-check' : 'pi pi-plus'"
            severity="success"
            @click="saveUser"
            :loading="userSaveLoading"
          />
        </div>
      </Dialog>

      <Dialog
        :visible="showNotificationDialog"
        @update:visible="showNotificationDialog = $event"
        :modal="true"
        :draggable="false"
        :closeOnEscape="false"
        :header="editingNotification ? '編輯公告' : '新增公告'"
        :style="{ width: '540px', maxWidth: '92vw' }"
        :autoFocus="false"
      >
        <div class="flex flex-column gap-4">
          <div class="flex flex-column gap-2">
            <label>標題</label>
            <InputText
              v-model="notificationForm.title"
              placeholder="輸入公告標題"
              class="w-full"
              :invalid="!!notificationFormErrors.title"
            />
            <Message
              v-if="notificationFormErrors.title"
              severity="error"
              size="small"
              variant="simple"
            >
              {{ notificationFormErrors.title }}
            </Message>
          </div>

          <div class="flex flex-column md:flex-row gap-3">
            <div class="flex-1 flex flex-column gap-2">
              <label>重要程度</label>
              <Select
                v-model="notificationForm.severity"
                :options="notificationSeverityOptions"
                optionLabel="label"
                optionValue="value"
                placeholder="選擇重要程度"
                class="w-full"
              />
            </div>
            <div class="flex align-items-center gap-2 mt-3 md:mt-5">
              <ToggleSwitch v-model="notificationForm.is_active" />
              <label class="m-0 font-medium">啟用公告</label>
            </div>
          </div>

          <div class="flex flex-column gap-2">
            <label>內容</label>
            <Textarea
              v-model="notificationForm.body"
              rows="6"
              autoResize
              class="w-full"
              placeholder="輸入公告內容"
              :invalid="!!notificationFormErrors.body"
            />
            <Message
              v-if="notificationFormErrors.body"
              severity="error"
              size="small"
              variant="simple"
            >
              {{ notificationFormErrors.body }}
            </Message>
          </div>

          <div class="flex flex-column gap-3">
            <div class="flex flex-column gap-2">
              <label>生效時間 (選填)</label>
              <DatePicker
                v-model="notificationForm.starts_at"
                showTime
                hourFormat="24"
                :showIcon="true"
                placeholder="選擇生效時間"
                class="w-full"
              />
            </div>
            <div class="flex flex-column gap-2">
              <label>結束時間 (選填)</label>
              <DatePicker
                v-model="notificationForm.ends_at"
                showTime
                hourFormat="24"
                :showIcon="true"
                placeholder="選擇結束時間"
                class="w-full"
                :invalid="!!notificationFormErrors.ends_at"
              />
              <Message
                v-if="notificationFormErrors.ends_at"
                severity="error"
                size="small"
                variant="simple"
              >
                {{ notificationFormErrors.ends_at }}
              </Message>
            </div>
          </div>
        </div>

        <div class="flex pt-6 justify-end gap-2.5">
          <Button
            label="取消"
            icon="pi pi-times"
            severity="secondary"
            @click="closeNotificationDialog"
          />
          <Button
            :label="editingNotification ? '更新' : '新增'"
            :icon="editingNotification ? 'pi pi-check' : 'pi pi-plus'"
            severity="success"
            @click="saveNotification"
            :loading="notificationSaveLoading"
          />
        </div>
      </Dialog>
    </div>
  </div>
</template>

<script setup>
import { CATEGORY_OPTIONS, getCategoryName } from '../constants/archive'
defineOptions({
  name: 'AdminView',
})

import { ref, computed, watch, onBeforeUnmount, onMounted, defineAsyncComponent } from 'vue'
import { useConfirm } from 'primevue/useconfirm'
import { useToast } from 'primevue/usetoast'
import { getCurrentUser } from '../utils/auth'
import { notifyError } from '../utils/notifyError'
import { formatRelativeTime } from '../utils/time'
import {
  getCourses,
  createCourse,
  updateCourse,
  deleteCourse,
  getUsers,
  createUser,
  updateUser,
  deleteUser,
  restoreUser,
  notificationService,
  reportService,
} from '../api'
import ReviewItems from '../components/ReviewItems.vue'
import { trackEvent, EVENTS } from '../utils/analytics'
import { STORAGE_KEYS, getLocalItem, setLocalItem } from '../utils/storage'
import { useMountOnce } from '../utils/useMountOnce'

const OperationLogTab = defineAsyncComponent(() => import('../components/OperationLogTab.vue'))
const SystemStatusTab = defineAsyncComponent(() => import('../components/SystemStatusTab.vue'))

const confirm = useConfirm()
const toast = useToast()

const courses = ref([])
const coursesLoading = ref(false)
const searchQuery = ref('')
const filterCategory = ref(null)

const courseSortMeta = ref([
  { field: 'category', order: 1 },
  { field: 'name', order: 1 },
])

const showCourseDialog = ref(false)
const editingCourse = ref(null)
const saveLoading = ref(false)

const courseForm = ref({
  name: '',
  category: '',
})

const courseFormErrors = ref({})
const users = ref([])
const usersTotal = ref(0)
const usersLoading = ref(false)
const userSearchQuery = ref('')
const filterUserType = ref(null)
const filterAccountType = ref(null)
const filterUserStatus = ref('active')
const userFirst = ref(0)
const userRows = ref(10)
let userRequestSeq = 0
let userSearchTimer = null

const userSortMeta = ref([
  { field: 'is_admin', order: -1 },
  { field: 'name', order: 1 },
])

const showUserDialog = ref(false)
const editingUser = ref(null)
const userSaveLoading = ref(false)

const userForm = ref({
  name: '',
  email: '',
  password: '',
  is_admin: false,
})

const userFormErrors = ref({})

const notifications = ref([])
const notificationsLoading = ref(false)
const notificationSearchQuery = ref('')
const notificationSeverityFilter = ref(null)

const notificationSortMeta = ref([
  { field: 'is_active', order: -1 },
  { field: 'effectiveOrder', order: -1 },
  { field: 'updated_at', order: -1 },
])

const notificationSeverityOptions = [
  { label: '一般', value: 'info' },
  { label: '重要', value: 'danger' },
]

const notificationSeverityFilterOptions = notificationSeverityOptions

const showNotificationDialog = ref(false)
const editingNotification = ref(null)
const notificationSaveLoading = ref(false)
const notificationForm = ref({
  title: '',
  body: '',
  severity: 'info',
  is_active: true,
  starts_at: null,
  ends_at: null,
})
const notificationFormErrors = ref({})

const currentUserId = computed(() => getCurrentUser()?.id)

const TAB_STORAGE_KEY = STORAGE_KEYS.local.ADMIN_CURRENT_TAB

const getInitialTab = () => {
  try {
    const savedTab = getLocalItem(TAB_STORAGE_KEY)
    if (savedTab && ['0', '1', '2', '3', '4', '5'].includes(savedTab)) {
      return savedTab
    }
  } catch (e) {
    console.error('Failed to load tab from storage:', e)
  }
  return '0'
}

const currentTab = ref(getInitialTab())
const logMounted = useMountOnce(() => currentTab.value === '4')
const statusMounted = useMountOnce(() => currentTab.value === '5')

// Review items that wait, shown on their tab
const pendingCount = ref(0)

onMounted(async () => {
  // The tab itself counts them when it is open
  if (currentTab.value === '3') return
  try {
    pendingCount.value = (await reportService.getPendingCount()).data.count
  } catch (error) {
    console.error('Error counting review items:', error)
  }
})

const categoryOptions = CATEGORY_OPTIONS

const userTypeFilterOptions = [
  { name: '管理員', value: true },
  { name: '一般使用者', value: false },
]

const accountTypeFilterOptions = [
  { name: '本地帳號', value: 'local' },
  { name: 'NYCU OAuth 帳號', value: 'nycu' },
  { name: 'Google OAuth 帳號', value: 'google' },
]

const userStatusFilterOptions = [
  { name: '正常', value: 'active' },
  { name: '已停權', value: 'suspended' },
  { name: '全部', value: 'all' },
]

const getCategorySeverity = (category) => {
  const severityMap = {
    freshman: 'info',
    sophomore: 'success',
    junior: 'warning',
    senior: 'danger',
    graduate: 'contrast',
    interdisciplinary: 'secondary',
  }
  return severityMap[category] || 'secondary'
}

const getNotificationSeverity = (severity) => {
  const map = {
    info: 'info',
    success: 'success',
    warning: 'warning',
    danger: 'danger',
  }
  return map[severity] || 'secondary'
}

const getNotificationSeverityLabel = (severity) => {
  const map = {
    info: '一般',
    success: '成功',
    warning: '提醒',
    danger: '重要',
  }
  return map[severity] || '未知'
}

const isNotificationEffective = (notification) => {
  if (!notification || !notification.is_active) {
    return false
  }

  const now = new Date()

  if (notification.starts_at) {
    const startsAt = new Date(notification.starts_at)
    if (!Number.isNaN(startsAt.getTime()) && startsAt > now) {
      return false
    }
  }

  if (notification.ends_at) {
    const endsAt = new Date(notification.ends_at)
    if (!Number.isNaN(endsAt.getTime()) && endsAt < now) {
      return false
    }
  }

  return true
}

const formatNotificationDate = (value) => {
  return formatRelativeTime(value)
}

const resetNotificationForm = () => {
  notificationForm.value = {
    title: '',
    body: '',
    severity: 'info',
    is_active: true,
    starts_at: null,
    ends_at: null,
  }
  notificationFormErrors.value = {}
  editingNotification.value = null
}

const toDate = (value) => {
  if (!value) return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}

const filteredCourses = computed(() => {
  let filtered = courses.value

  if (searchQuery.value) {
    const query = searchQuery.value.toLowerCase()
    filtered = filtered.filter((course) => course.name.toLowerCase().includes(query))
  }

  if (filterCategory.value) {
    filtered = filtered.filter((course) => course.category === filterCategory.value)
  }

  return filtered
})

const filteredNotifications = computed(() => {
  let filtered = notifications.value

  if (notificationSearchQuery.value) {
    const query = notificationSearchQuery.value.toLowerCase()
    filtered = filtered.filter(
      (notification) =>
        notification.title.toLowerCase().includes(query) ||
        notification.body.toLowerCase().includes(query)
    )
  }

  if (notificationSeverityFilter.value) {
    filtered = filtered.filter(
      (notification) => notification.severity === notificationSeverityFilter.value
    )
  }

  return filtered.map((notification) => {
    const effectiveOrder = isNotificationEffective(notification) ? 1 : 0
    return {
      ...notification,
      effectiveOrder,
    }
  })
})

// Kept rows are refreshed quietly once they are older than this
const LIST_MAX_AGE_MS = 60 * 1000
// Bumped by every change made here, so a list asked for before it does not undo it
const listGenerations = { courses: 0, notifications: 0 }

// Changes the list from a saved item without loading it again, unless the list never
// arrived: the rows shown would then be only this item
const changeCourses = (update) => {
  listGenerations.courses += 1
  courses.value = update(courses.value)
  loadTabUnlessLoaded('0')
}

const changeNotifications = (update) => {
  listGenerations.notifications += 1
  notifications.value = update(notifications.value)
  loadTabUnlessLoaded('2')
}

// `quiet`: a refresh of rows already shown, without the loading state or an error toast
const loadCourses = async ({ quiet = false } = {}) => {
  const generation = listGenerations.courses
  if (!quiet) coursesLoading.value = true
  try {
    const response = await getCourses()
    if (generation !== listGenerations.courses) return false
    courses.value = response.data
    return true
  } catch (error) {
    if (quiet) console.error('重新整理課程失敗:', error)
    else
      notifyError(toast, error, { log: '載入課程失敗:', summary: '錯誤', detail: '載入課程失敗' })
    return false
  } finally {
    if (!quiet) coursesLoading.value = false
  }
}

const toUserSortParam = (meta) =>
  (meta || []).map(({ field, order }) => (order === -1 ? `-${field}` : field)).join(',')

const loadUsers = async ({ quiet = false } = {}) => {
  // Ignore responses that arrive after a newer request was made
  const requestId = ++userRequestSeq
  if (!quiet) usersLoading.value = true
  try {
    const params = {
      page: Math.floor(userFirst.value / userRows.value) + 1,
      page_size: userRows.value,
      sort: toUserSortParam(userSortMeta.value),
    }
    const search = userSearchQuery.value.trim()
    if (search) params.search = search
    if (filterUserType.value !== null) params.is_admin = filterUserType.value
    if (filterAccountType.value) params.account_type = filterAccountType.value
    params.status = filterUserStatus.value

    const response = await getUsers(params)
    if (requestId !== userRequestSeq) return
    users.value = response.data.items
    usersTotal.value = response.data.total
    return true
  } catch (error) {
    if (quiet) console.error('重新整理使用者失敗:', error)
    else
      notifyError(toast, error, {
        log: '載入使用者失敗:',
        summary: '錯誤',
        detail: '載入使用者失敗',
      })
    return false
  } finally {
    if (requestId === userRequestSeq) usersLoading.value = false
  }
}

const onUserPage = (event) => {
  userFirst.value = event.first
  userRows.value = event.rows
  loadUsers()
}

const onUserSort = (event) => {
  userSortMeta.value = event.multiSortMeta ?? []
  userFirst.value = 0
  loadUsers()
}

const reloadUsersFromFirstPage = () => {
  userFirst.value = 0
  loadUsers()
}

watch(userSearchQuery, () => {
  clearTimeout(userSearchTimer)
  userSearchTimer = setTimeout(reloadUsersFromFirstPage, 300)
})

watch([filterUserType, filterAccountType, filterUserStatus], reloadUsersFromFirstPage)

onBeforeUnmount(() => clearTimeout(userSearchTimer))

const loadNotifications = async ({ quiet = false } = {}) => {
  const generation = listGenerations.notifications
  if (!quiet) notificationsLoading.value = true
  try {
    const { data } = await notificationService.getAllAdmin()
    if (generation !== listGenerations.notifications) return false
    notifications.value = Array.isArray(data) ? data : []
    return true
  } catch (error) {
    if (quiet) console.error('重新整理公告失敗:', error)
    else
      notifyError(toast, error, { log: '載入公告失敗:', summary: '錯誤', detail: '載入公告失敗' })
    return false
  } finally {
    if (!quiet) notificationsLoading.value = false
  }
}

const openCreateDialog = () => {
  courseForm.value = {
    name: '',
    category: '',
  }
  courseFormErrors.value = {}
  editingCourse.value = null
  showCourseDialog.value = true
  trackEvent(EVENTS.CREATE_COURSE, { action: 'open-dialog' })
}

const openEditDialog = (course) => {
  courseForm.value = {
    name: course.name,
    category: course.category,
  }
  courseFormErrors.value = {}
  editingCourse.value = course
  showCourseDialog.value = true
  trackEvent(EVENTS.UPDATE_COURSE, { action: 'open-dialog', courseName: course.name })
}

const closeCourseDialog = () => {
  showCourseDialog.value = false
  courseForm.value = {
    name: '',
    category: '',
  }
  courseFormErrors.value = {}
  editingCourse.value = null
}

const validateCourseForm = () => {
  const errors = {}

  if (!courseForm.value.name.trim()) {
    errors.name = '課程名稱是必填欄位'
  }

  if (!courseForm.value.category) {
    errors.category = '分類是必填欄位'
  }

  courseFormErrors.value = errors
  return Object.keys(errors).length === 0
}

const saveCourse = async () => {
  if (!validateCourseForm()) return

  saveLoading.value = true
  try {
    if (editingCourse.value) {
      const { data } = await updateCourse(editingCourse.value.id, courseForm.value)
      changeCourses((list) => list.map((course) => (course.id === data.id ? data : course)))
      trackEvent(EVENTS.UPDATE_COURSE, {
        action: 'submit',
        courseName: courseForm.value.name,
        category: courseForm.value.category,
      })
      toast.add({
        severity: 'success',
        summary: '成功',
        detail: '課程更新成功',
        life: 3000,
      })
    } else {
      const { data } = await createCourse(courseForm.value)
      changeCourses((list) => [...list, data])
      trackEvent(EVENTS.CREATE_COURSE, {
        action: 'submit',
        courseName: courseForm.value.name,
        category: courseForm.value.category,
      })
      toast.add({
        severity: 'success',
        summary: '成功',
        detail: '課程新增成功',
        life: 3000,
      })
    }
    closeCourseDialog()
  } catch (error) {
    notifyError(toast, error, {
      log: '儲存課程失敗:',
      summary: '錯誤',
      detail: editingCourse.value ? '課程更新失敗' : '課程新增失敗',
    })
  } finally {
    saveLoading.value = false
  }
}

const confirmDeleteCourse = (course) => {
  confirm.require({
    message: `確定要刪除課程「${course.name}」嗎？此課程底下的所有考古題也會一併刪除，且無法從後台復原。`,
    header: '刪除確認',
    icon: 'pi pi-exclamation-triangle',
    rejectClass: 'p-button-secondary p-button-outlined',
    acceptClass: 'p-button-danger',
    rejectLabel: '取消',
    acceptLabel: '刪除',
    accept: () => deleteCourseAction(course),
  })
}

const deleteCourseAction = async (course) => {
  try {
    const response = await deleteCourse(course.id)
    trackEvent(EVENTS.DELETE_COURSE, {
      courseName: course.name,
      category: course.category,
    })
    const deletedArchives = response?.data?.deleted_archives
    toast.add({
      severity: 'success',
      summary: '成功',
      detail:
        typeof deletedArchives === 'number'
          ? `課程已刪除，連同 ${deletedArchives} 份考古題`
          : '課程刪除成功',
      life: 3000,
    })
    changeCourses((list) => list.filter((item) => item.id !== course.id))
  } catch (error) {
    notifyError(toast, error, { log: '刪除課程失敗:', summary: '錯誤', detail: '課程刪除失敗' })
  }
}

const openCreateUserDialog = () => {
  userForm.value = {
    name: '',
    email: '',
    password: '',
    is_admin: false,
  }
  userFormErrors.value = {}
  editingUser.value = null
  showUserDialog.value = true
  trackEvent(EVENTS.CREATE_USER, { action: 'open-dialog' })
}

const openEditUserDialog = (user) => {
  userForm.value = {
    name: user.name,
    email: user.email,
    password: '',
    is_admin: user.is_admin,
  }
  userFormErrors.value = {}
  editingUser.value = user
  showUserDialog.value = true
  trackEvent(EVENTS.UPDATE_USER, { action: 'open-dialog' })
}

const closeUserDialog = () => {
  showUserDialog.value = false
  userForm.value = {
    name: '',
    email: '',
    password: '',
    is_admin: false,
  }
  userFormErrors.value = {}
  editingUser.value = null
}

const validateUserForm = () => {
  const errors = {}

  if (!userForm.value.name.trim()) {
    errors.name = '使用者名稱是必填欄位'
  }

  if (!userForm.value.email.trim()) {
    errors.email = '電子郵件是必填欄位'
  } else if (!/\S+@\S+\.\S+/.test(userForm.value.email)) {
    errors.email = '電子郵件格式不正確'
  }

  if (!editingUser.value && !userForm.value.password.trim()) {
    errors.password = '密碼是必填欄位'
  }

  userFormErrors.value = errors
  return Object.keys(errors).length === 0
}

const saveUser = async () => {
  if (!validateUserForm()) return

  userSaveLoading.value = true
  try {
    if (editingUser.value) {
      const updateData = {
        name: userForm.value.name,
        email: userForm.value.email,
        is_admin: userForm.value.is_admin,
      }
      if (userForm.value.password.trim()) {
        updateData.password = userForm.value.password
      }
      await updateUser(editingUser.value.id, updateData)
      trackEvent(EVENTS.UPDATE_USER, {
        action: 'submit',
        isAdmin: userForm.value.is_admin,
      })
      toast.add({
        severity: 'success',
        summary: '成功',
        detail: '使用者更新成功',
        life: 3000,
      })
    } else {
      await createUser(userForm.value)
      trackEvent(EVENTS.CREATE_USER, {
        action: 'submit',
        isAdmin: userForm.value.is_admin,
      })
      toast.add({
        severity: 'success',
        summary: '成功',
        detail: '使用者新增成功',
        life: 3000,
      })
    }
    closeUserDialog()
    await loadUsers()
  } catch (error) {
    notifyError(toast, error, {
      log: '儲存使用者失敗:',
      summary: '錯誤',
      detail: editingUser.value ? '使用者更新失敗' : '使用者新增失敗',
    })
  } finally {
    userSaveLoading.value = false
  }
}

const confirmDeleteUser = (user) => {
  confirm.require({
    message: `確定要停權使用者「${user.name}」嗎？停權後將無法登入，管理員權限也會被移除；之後可在「已停權」中恢復。`,
    header: '停權確認',
    icon: 'pi pi-exclamation-triangle',
    rejectClass: 'p-button-secondary p-button-outlined',
    acceptClass: 'p-button-danger',
    rejectLabel: '取消',
    acceptLabel: '停權',
    accept: () => deleteUserAction(user),
  })
}

const deleteUserAction = async (user) => {
  try {
    await deleteUser(user.id)
    trackEvent(EVENTS.DELETE_USER, {
      isAdmin: user.is_admin,
    })
    toast.add({
      severity: 'success',
      summary: '成功',
      detail: '使用者已停權',
      life: 3000,
    })
    await loadUsers()
  } catch (error) {
    notifyError(toast, error, { log: '停權使用者失敗:', summary: '錯誤', detail: '使用者停權失敗' })
  }
}

const confirmRestoreUser = (user) => {
  confirm.require({
    message: `確定要恢復使用者「${user.name}」嗎？恢復後為一般使用者，如需管理員權限請另外設定。`,
    header: '恢復確認',
    icon: 'pi pi-replay',
    rejectClass: 'p-button-secondary p-button-outlined',
    acceptClass: 'p-button-success',
    rejectLabel: '取消',
    acceptLabel: '恢復',
    accept: () => restoreUserAction(user),
  })
}

const restoreUserAction = async (user) => {
  try {
    await restoreUser(user.id)
    toast.add({
      severity: 'success',
      summary: '成功',
      detail: '使用者已恢復',
      life: 3000,
    })
    await loadUsers()
  } catch (error) {
    notifyError(toast, error, { log: '恢復使用者失敗:', summary: '錯誤', detail: '使用者恢復失敗' })
  }
}

const openNotificationCreateDialog = () => {
  resetNotificationForm()
  showNotificationDialog.value = true
  trackEvent(EVENTS.CREATE_NOTIFICATION, { action: 'open-dialog' })
}

const openNotificationEditDialog = (notification) => {
  notificationForm.value = {
    title: notification.title,
    body: notification.body,
    severity: notification.severity,
    is_active: notification.is_active,
    starts_at: toDate(notification.starts_at),
    ends_at: toDate(notification.ends_at),
  }
  notificationFormErrors.value = {}
  editingNotification.value = notification
  showNotificationDialog.value = true
  trackEvent(EVENTS.UPDATE_NOTIFICATION, {
    action: 'open-dialog',
    notificationId: notification.id,
  })
}

const closeNotificationDialog = () => {
  showNotificationDialog.value = false
  resetNotificationForm()
}

const validateNotificationForm = () => {
  const errors = {}

  if (!notificationForm.value.title.trim()) {
    errors.title = '公告標題是必填欄位'
  }

  if (!notificationForm.value.body.trim()) {
    errors.body = '公告內容是必填欄位'
  }

  if (notificationForm.value.starts_at && notificationForm.value.ends_at) {
    if (notificationForm.value.ends_at.getTime() < notificationForm.value.starts_at.getTime()) {
      errors.ends_at = '結束時間需晚於生效時間'
    }
  }

  notificationFormErrors.value = errors
  return Object.keys(errors).length === 0
}

const saveNotification = async () => {
  if (!validateNotificationForm()) {
    return
  }

  notificationSaveLoading.value = true
  const payload = {
    title: notificationForm.value.title.trim(),
    body: notificationForm.value.body.trim(),
    severity: notificationForm.value.severity,
    is_active: notificationForm.value.is_active,
    starts_at: notificationForm.value.starts_at
      ? notificationForm.value.starts_at.toISOString()
      : null,
    ends_at: notificationForm.value.ends_at ? notificationForm.value.ends_at.toISOString() : null,
  }

  try {
    if (editingNotification.value) {
      const { data } = await notificationService.update(editingNotification.value.id, payload)
      // Newest change first, as the server lists them
      changeNotifications((list) => [data, ...list.filter((item) => item.id !== data.id)])
      trackEvent(EVENTS.UPDATE_NOTIFICATION, {
        action: 'submit',
        notificationId: editingNotification.value.id,
      })
      toast.add({
        severity: 'success',
        summary: '成功',
        detail: '公告更新成功',
        life: 3000,
      })
    } else {
      const { data } = await notificationService.create(payload)
      changeNotifications((list) => [data, ...list])
      trackEvent(EVENTS.CREATE_NOTIFICATION, { action: 'submit' })
      toast.add({
        severity: 'success',
        summary: '成功',
        detail: '公告新增成功',
        life: 3000,
      })
    }
    closeNotificationDialog()
  } catch (error) {
    notifyError(toast, error, {
      log: '儲存公告失敗:',
      summary: '錯誤',
      detail: editingNotification.value ? '公告更新失敗' : '公告新增失敗',
    })
  } finally {
    notificationSaveLoading.value = false
  }
}

const confirmDeleteNotification = (notification) => {
  confirm.require({
    message: `確定要刪除公告「${notification.title}」嗎？`,
    header: '刪除確認',
    icon: 'pi pi-exclamation-triangle',
    rejectClass: 'p-button-secondary p-button-outlined',
    acceptClass: 'p-button-danger',
    rejectLabel: '取消',
    acceptLabel: '刪除',
    accept: () => deleteNotificationAction(notification),
  })
}

const deleteNotificationAction = async (notification) => {
  try {
    await notificationService.remove(notification.id)
    trackEvent(EVENTS.DELETE_NOTIFICATION, { notificationId: notification.id })
    toast.add({
      severity: 'success',
      summary: '成功',
      detail: '公告刪除成功',
      life: 3000,
    })
    changeNotifications((list) => list.filter((item) => item.id !== notification.id))
  } catch (error) {
    notifyError(toast, error, { log: '刪除公告失敗:', summary: '錯誤', detail: '公告刪除失敗' })
  }
}

// Google accounts were created through Google sign-in and have no student id yet
const accountType = (user) => {
  if (user.is_local) return { label: '本地帳號', severity: 'info' }
  if (user.oauth_provider === 'google') return { label: 'Google OAuth 帳號', severity: 'contrast' }
  return { label: 'NYCU OAuth 帳號', severity: 'warning' }
}

const formatDateTime = (dateString) => {
  if (!dateString) return '從未登入'
  return formatRelativeTime(dateString)
}

// Persist the current tab in localStorage
const saveTabToStorage = (tabValue) => {
  try {
    setLocalItem(TAB_STORAGE_KEY, tabValue)
  } catch (e) {
    console.error('Failed to save tab to storage:', e)
  }
}

// Changes made here update the lists from the server's answers. Switching back to a tab
// shows its rows at once and refreshes them quietly once they are a minute old.
const tabLoadedAt = {}
const tabLoaders = { 0: loadCourses, 1: loadUsers, 2: loadNotifications }

const loadTabData = async (value) => {
  const tab = String(value)
  const load = tabLoaders[tab]
  if (!load) return
  const loadedAt = tabLoadedAt[tab]
  if (loadedAt !== undefined && Date.now() - loadedAt <= LIST_MAX_AGE_MS) return
  if (await load({ quiet: loadedAt !== undefined })) tabLoadedAt[tab] = Date.now()
}

const loadTabUnlessLoaded = (tab) => {
  if (tabLoadedAt[tab] === undefined) loadTabData(tab)
}

const handleTabChange = (value) => {
  const tabValue = String(value)
  currentTab.value = tabValue
  saveTabToStorage(tabValue)

  const tabNames = {
    0: 'courses',
    1: 'users',
    2: 'notifications',
    3: 'review-items',
    4: 'operation-log',
    5: 'system-status',
  }

  trackEvent(EVENTS.SWITCH_TAB, {
    tab: tabNames[tabValue] || tabValue,
  })
}

// What the operation log is asked to show, from another tab
const logRequest = ref(null)

const showDownloads = ({ title, details }) => {
  logRequest.value = {
    user: { id: details.user_id, name: title },
    action: 'download',
    day: details.day,
  }
  handleTabChange('4')
}

// From the operation log: show the tab of a course, user or notification with only it
const showInItsTab = (type, name) => {
  if (type === 'course') {
    searchQuery.value = name
    filterCategory.value = null
    handleTabChange('0')
  } else if (type === 'user') {
    userSearchQuery.value = name
    filterUserType.value = null
    filterAccountType.value = null
    filterUserStatus.value = 'all'
    handleTabChange('1')
  } else {
    notificationSearchQuery.value = name
    notificationSeverityFilter.value = null
    handleTabChange('2')
  }
}

watch(
  currentTab,
  async (value) => {
    await loadTabData(value)
  },
  { immediate: true }
)
</script>

<style scoped>
.admin-container {
  background: var(--p-tabs-tabpanel-background);
}

.card {
  background-color: var(--bg-primary);
}

:deep(.p-tabs) {
  background: var(--p-tabs-tabpanel-background);
}

:deep(.p-datatable) {
  background: var(--bg-primary);
}

:deep(.p-datatable-thead > tr > th) {
  background: var(--bg-primary);
  border-color: var(--border-color);
}

:deep(.p-datatable-tbody > tr > td) {
  background: var(--bg-primary);
  border-color: var(--border-color);
}

:deep(.p-dialog) {
  background: var(--bg-primary);
}

:deep(.p-dialog-header) {
  background: var(--bg-primary);
  border-color: var(--border-color);
}

:deep(.p-dialog-content) {
  background: var(--bg-primary);
}

.search-icon {
  position: absolute;
  left: 1rem;
  top: 50%;
  margin-top: -0.5rem;
}

.relative {
  position: relative;
}

.search-container {
  display: flex;
  gap: 1rem;
  align-items: center;
  flex-wrap: wrap;
}

/* Mobile responsive adjustments */
@media (max-width: 768px) {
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
  :deep(.p-dialog .p-password-input) {
    font-size: 0.875rem;
  }

  :deep(.p-dialog .p-checkbox-label) {
    font-size: 0.875rem;
  }

  /* Table adjustments for mobile */
  :deep(.p-datatable) {
    font-size: 0.875rem;
    overflow-x: auto;
  }

  :deep(.p-datatable-table) {
    min-width: 600px;
    width: 100%;
  }

  :deep(.p-datatable .p-datatable-thead > tr > th),
  :deep(.p-datatable .p-datatable-tbody > tr > td) {
    white-space: nowrap;
  }

  :deep(.p-datatable .p-button) {
    white-space: nowrap;
  }

  :deep(.p-paginator) {
    font-size: 0.875rem;
  }
}

/* Desktop table overflow handling */
@media (min-width: 769px) {
  :deep(.p-datatable) {
    overflow-x: auto;
  }

  :deep(.p-datatable-table) {
    min-width: 800px;
    width: 100%;
  }

  :deep(.p-datatable .p-datatable-thead > tr > th),
  :deep(.p-datatable .p-datatable-tbody > tr > td) {
    white-space: nowrap;
  }

  :deep(.p-datatable .p-button) {
    white-space: nowrap;
  }

  /* Ensure buttons don't wrap on desktop */
  :deep(.p-datatable .flex.gap-2) {
    flex-wrap: nowrap;
    gap: 0.5rem;
  }
}
</style>
