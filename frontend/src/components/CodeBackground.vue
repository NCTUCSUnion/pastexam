<template>
  <span class="code-background-layer" aria-hidden="true"><canvas ref="canvasEl"></canvas></span>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useTheme } from '../utils/useTheme'
import { createLetterField } from '../utils/letterField'

const { isDarkTheme } = useTheme()
const canvasEl = ref(null)
let field = null

onMounted(() => {
  field = createLetterField(canvasEl.value, { dark: isDarkTheme.value })
})

watch(isDarkTheme, (dark) => field?.setDark(dark))

onBeforeUnmount(() => field?.destroy())
</script>
