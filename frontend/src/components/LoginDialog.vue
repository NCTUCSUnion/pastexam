<template>
  <Dialog
    :visible="visible"
    @update:visible="visible = $event"
    header="登入"
    :modal="true"
    :draggable="false"
    :closeOnEscape="false"
    :style="{ width: '350px', maxWidth: '85vw' }"
    :autoFocus="false"
  >
    <div class="p-fluid w-full">
      <div class="field mt-2 w-full">
        <FloatLabel variant="on" class="w-full">
          <InputText
            id="username"
            v-model="username"
            class="w-full"
            @keyup.enter="$emit('local-login')"
          />
          <label for="username">帳號</label>
        </FloatLabel>
      </div>
      <div class="field mt-3 w-full">
        <FloatLabel variant="on" class="w-full">
          <Password
            id="password"
            v-model="password"
            toggleMask
            :feedback="false"
            class="w-full"
            inputClass="w-full"
            @keyup.enter="$emit('local-login')"
          />
          <label for="password">密碼</label>
        </FloatLabel>
      </div>
      <div class="field mt-4">
        <Button
          label="登入"
          type="submit"
          class="p-button-primary w-full"
          @click="$emit('local-login')"
          :loading="loading"
        />
      </div>

      <div class="field mt-3">
        <Divider align="center">
          <span class="text-sm text-600">OR</span>
        </Divider>
      </div>

      <div class="flex justify-content-between mt-3">
        <Button
          icon="pi pi-graduation-cap"
          label="NYCU OAuth"
          class="p-button-secondary p-button-outlined w-full"
          @click="$emit('oauth-login')"
        />
      </div>
      <div v-if="googleLoginEnabled" class="flex justify-content-between mt-2">
        <Button
          icon="pi pi-google"
          label="Google OAuth"
          class="p-button-secondary p-button-outlined w-full"
          @click="$emit('google-login')"
        />
      </div>
    </div>
  </Dialog>
</template>

<script setup>
// Markup of the Navbar login dialog; the login logic stays in Navbar.
// Kept separate so its form components are only downloaded when someone logs in.
const visible = defineModel('visible', { type: Boolean, default: false })
const username = defineModel('username', { type: String, default: '' })
const password = defineModel('password', { type: String, default: '' })

defineProps({
  loading: { type: Boolean, default: false },
  googleLoginEnabled: { type: Boolean, default: false },
})

defineEmits(['local-login', 'oauth-login', 'google-login'])
</script>

<style scoped>
:deep(.p-password) {
  width: 100%;
}

:deep(.p-password-input) {
  width: 100%;
}

:deep(.p-inputtext) {
  width: 100%;
}

:deep(.p-float-label) {
  width: 100%;
}
</style>
