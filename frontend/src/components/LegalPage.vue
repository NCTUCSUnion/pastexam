<template>
  <div class="legal-page">
    <article class="legal-content">
      <h1>{{ title }}</h1>
      <p class="legal-date">最後修訂日期：{{ revisedOn }}</p>
      <slot />
    </article>
  </div>
</template>

<script setup>
// Shared layout of the terms of service and the privacy policy
defineProps({
  title: { type: String, required: true },
  revisedOn: { type: String, required: true },
})
</script>

<style scoped>
.legal-page {
  height: 100%;
  overflow-y: auto;
}

.legal-content {
  max-width: 46rem;
  margin: 0 auto;
  padding: 2rem 1.25rem 3rem;
  line-height: 1.8;
}

.legal-content h1 {
  margin: 0;
  font-size: 1.6rem;
  font-weight: 700;
  line-height: 1.4;
}

.legal-date {
  margin: 0.5rem 0 1.25rem;
  color: var(--text-secondary);
}

.legal-content :deep(h2) {
  margin: 1.75rem 0 0.5rem;
  font-size: 1.1rem;
  font-weight: 600;
}

.legal-content :deep(p) {
  margin: 0.35rem 0;
}

.legal-content :deep(ol) {
  margin: 0.35rem 0;
  padding: 0;
  list-style: none;
  counter-reset: item;
}

/* Numbered （一）, （二） … as in Taiwanese legal texts */
.legal-content :deep(li) {
  display: flex;
  gap: 0.35rem;
  margin: 0.25rem 0;
  counter-increment: item;
}

.legal-content :deep(li)::before {
  flex: none;
  content: '（' counter(item, trad-chinese-informal) '）';
}

.legal-content :deep(a) {
  color: var(--p-primary-color);
}
</style>
