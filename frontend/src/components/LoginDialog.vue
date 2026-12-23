<template>
  <Dialog
    :visible="visible"
    @update:visible="visible = $event"
    header="登入"
    :modal="true"
    :draggable="false"
    :closeOnEscape="false"
    :style="{ width: '26rem', maxWidth: 'calc(100vw - 2rem)' }"
    :autoFocus="false"
  >
    <div class="w-full">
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
          class="w-full"
          @click="$emit('local-login')"
          :loading="loading"
        />
      </div>

      <div class="field mt-3">
        <Divider align="center">
          <span class="text-sm text-600">OR</span>
        </Divider>
      </div>

      <div class="flex gap-2 mt-3">
        <Button
          icon="pi pi-graduation-cap"
          label="NYCU OAuth"
          class="p-button-secondary p-button-outlined flex-1"
          @click="$emit('oauth-login')"
        />
        <Button
          v-if="googleLoginEnabled"
          icon="pi pi-google"
          label="Google OAuth"
          class="p-button-secondary p-button-outlined flex-1"
          @click="$emit('google-login')"
        />
      </div>

      <!-- New tabs, so reading them does not close the login -->
      <p class="login-consent">
        登入即代表您同意<a href="/terms" target="_blank">服務條款</a>與<a
          href="/privacy"
          target="_blank"
          >隱私權政策</a
        >
      </p>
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
.login-consent {
  margin: 1rem 0 0;
  text-align: center;
  font-size: 0.8125rem;
  color: var(--text-secondary);
}

.login-consent a {
  color: var(--p-primary-color);
}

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
