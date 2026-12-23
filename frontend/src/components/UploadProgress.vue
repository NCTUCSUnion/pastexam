<template>
  <div class="upload-progress">
    <svg class="stage" :class="step" viewBox="0 0 240 190" role="img" :aria-label="current.label">
      <ellipse class="shadow" cx="120" cy="172" rx="44" ry="6" />

      <g v-if="step === 'uploading'" class="wind">
        <path d="M34 72h26M24 96h34M38 120h20" />
      </g>

      <g v-if="step === 'compressing'" class="pads">
        <rect class="pad left" x="28" y="66" width="16" height="78" rx="7" />
        <rect class="pad right" x="196" y="66" width="16" height="78" rx="7" />
      </g>

      <g class="body">
        <path class="limb leg-left" d="M106 146v18h-8" />
        <path class="limb leg-right" d="M134 146v18h8" />
        <template v-if="step === 'done'">
          <path class="limb" d="M82 102q-18-4-22-28" />
          <path class="limb" d="M158 102q18-4 22-28" />
        </template>
        <template v-else>
          <path class="limb arm-left" d="M82 104q-14 4-16 18" />
          <path class="limb arm-right" d="M158 104q14 4 16 18" />
        </template>

        <path
          class="paper"
          d="M88 40h48l22 22v78a8 8 0 0 1-8 8H90a8 8 0 0 1-8-8V46a6 6 0 0 1 6-6z"
        />
        <path class="fold" d="M136 40l22 22h-16a6 6 0 0 1-6-6z" />
        <path class="lines" d="M96 58h28M96 70h40M96 130h48" />
        <text class="grade" x="136" y="137">A+</text>

        <ellipse class="cheek" cx="98" cy="106" rx="6" ry="4" />
        <ellipse class="cheek" cx="142" cy="106" rx="6" ry="4" />
        <template v-if="step === 'waiting'">
          <path class="face" d="M100 95q5 4 10 0M130 95q5 4 10 0" />
          <ellipse class="mouth-open" cx="120" cy="110" rx="3" ry="4" />
        </template>
        <template v-else-if="step === 'compressing'">
          <path class="face" d="M101 90l8 5-8 5M139 90l-8 5 8 5" />
          <path class="face" d="M112 111q4-4 8 0t8 0" />
        </template>
        <template v-else-if="step === 'done'">
          <path class="face" d="M100 97q5-7 10 0M130 97q5-7 10 0" />
          <path class="mouth-open" d="M111 106h18q-2 11-9 11t-9-11z" />
        </template>
        <template v-else>
          <g class="eyes">
            <circle cx="105" cy="95" r="4" />
            <circle cx="135" cy="95" r="4" />
          </g>
          <path class="face" d="M114 107q6 6 12 0" />
        </template>
        <path
          v-if="step === 'reading_text'"
          class="glasses"
          d="M94 95a11 11 0 1 0 22 0a11 11 0 1 0-22 0M124 95a11 11 0 1 0 22 0a11 11 0 1 0-22 0M116 93q4-3 8 0"
        />
      </g>

      <g v-if="step === 'checking'" class="lens">
        <circle class="lens-glass" cx="120" cy="88" r="21" />
        <path class="lens-handle" d="M135 103l17 17" />
      </g>

      <g v-if="step === 'reading_text'" class="letters">
        <text x="174" y="76">文</text>
        <text x="200" y="98">A</text>
        <text x="182" y="126">字</text>
        <text x="54" y="96">?</text>
      </g>

      <g v-if="step === 'waiting'" class="letters sleepy">
        <text x="164" y="60">z</text>
        <text x="178" y="46">z</text>
        <text x="194" y="32">Z</text>
      </g>

      <g v-if="step === 'done'" class="confetti">
        <rect
          v-for="(piece, index) in CONFETTI"
          :key="index"
          :x="piece[0]"
          y="6"
          width="6"
          height="9"
          rx="1.5"
          :fill="piece[1]"
          :style="{ animationDelay: `${piece[2]}s` }"
        />
      </g>
    </svg>

    <div class="current" aria-live="polite">
      {{ current.label
      }}<span v-if="step !== 'done'" class="dots" aria-hidden="true"><i>.</i><i>.</i><i>.</i></span>
    </div>
    <div v-if="step === 'uploading'" class="bar"><span :style="{ width: `${percent}%` }" /></div>
    <div v-else-if="savedText" class="saved">{{ savedText }}</div>

    <ol class="steps">
      <li v-for="(item, index) in STEPS" :key="item.name" :class="stateOf(index)">
        <i :class="stateOf(index) === 'past' ? 'pi pi-check' : item.icon" />
        <span>{{ item.name }}</span>
      </li>
    </ol>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { formatFileSize } from '../utils/fileSize'

const STEPS = [
  { name: '檔案上傳', icon: 'pi pi-cloud-upload' },
  { name: '安全性掃描', icon: 'pi pi-shield' },
  { name: '檔案壓縮', icon: 'pi pi-box' },
  { name: '文字辨識', icon: 'pi pi-align-left' },
]
const STATES = {
  uploading: { index: 0, label: '檔案上傳中' },
  checking: { index: 1, label: '安全性掃描中' },
  waiting: { index: 2, label: '等候處理中' },
  compressing: { index: 2, label: '檔案壓縮中' },
  reading_text: { index: 3, label: '文字辨識中' },
  done: { index: 4, label: '上傳完成' },
}
const CONFETTI = [
  [40, '#f472b6', 0],
  [66, '#60a5fa', 0.5],
  [92, '#facc15', 0.2],
  [120, '#34d399', 0.8],
  [146, '#a78bfa', 0.1],
  [172, '#fb923c', 0.6],
  [198, '#38bdf8', 0.3],
]

const props = defineProps({
  step: { type: String, required: true },
  percent: { type: Number, default: 0 },
  // Instead of the label of the step
  label: { type: String, default: '' },
  sizeBefore: { type: Number, default: 0 },
  sizeAfter: { type: Number, default: 0 },
})

const current = computed(() => ({
  ...STATES[props.step],
  ...(props.label && { label: props.label }),
}))
const stateOf = (index) =>
  index < current.value.index ? 'past' : index === current.value.index ? 'now' : 'next'
const savedText = computed(() =>
  props.step === 'done' && props.sizeAfter && props.sizeAfter < props.sizeBefore
    ? `${formatFileSize(props.sizeBefore)} → ${formatFileSize(props.sizeAfter)}`
    : ''
)
</script>

<style scoped>
.upload-progress {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.75rem;
  padding: 0.5rem 0 1rem;
}
.stage {
  width: min(260px, 70vw);
  overflow: visible;
  --ink: #475569;
  --accent: var(--p-primary-color);
}
.stage * {
  transform-box: fill-box;
}
.shadow {
  fill: currentColor;
  opacity: 0.12;
  transform-origin: center;
}
.body {
  transform-origin: 50% 100%;
}
.paper {
  fill: #fff;
  stroke: var(--ink);
  stroke-width: 3;
  stroke-linejoin: round;
}
.fold {
  fill: #dbeafe;
  stroke: var(--ink);
  stroke-width: 3;
  stroke-linejoin: round;
}
.lines {
  stroke: #cbd5e1;
  stroke-width: 4;
  stroke-linecap: round;
}
.grade {
  fill: #ef4444;
  font: 700 13px sans-serif;
  text-anchor: middle;
  stroke: #fff;
  stroke-width: 5;
  paint-order: stroke;
}
.limb,
.face,
.glasses {
  fill: none;
  stroke: var(--ink);
  stroke-width: 3;
  stroke-linecap: round;
  stroke-linejoin: round;
}
/* Also seen against the dark background */
.limb {
  stroke: #94a3b8;
  stroke-width: 4;
}
.arm-left {
  transform-origin: 100% 0;
}
.arm-right {
  transform-origin: 0 0;
}
.eyes {
  fill: var(--ink);
  transform-origin: center;
}
.cheek {
  fill: #fda4af;
  opacity: 0.8;
}
.mouth-open {
  fill: #fb7185;
  stroke: var(--ink);
  stroke-width: 2.5;
  stroke-linejoin: round;
}
.glasses {
  fill: rgb(191 219 254 / 45%);
}
.wind {
  fill: none;
  stroke: var(--accent);
  stroke-width: 4;
  stroke-linecap: round;
  animation: wind 0.7s linear infinite;
}
.pad {
  fill: var(--accent);
}
.lens-glass {
  fill: rgb(147 197 253 / 35%);
  stroke: var(--accent);
  stroke-width: 5;
}
.lens-handle {
  stroke: var(--accent);
  stroke-width: 8;
  stroke-linecap: round;
}
.letters text {
  fill: var(--accent);
  font: 700 17px sans-serif;
  text-anchor: middle;
  animation: float 1.8s ease-in-out infinite;
}
.letters text:nth-child(2) {
  animation-delay: 0.45s;
}
.letters text:nth-child(3) {
  animation-delay: 0.9s;
}
.letters text:nth-child(4) {
  animation-delay: 1.35s;
}

.uploading .body {
  animation: hop 0.7s ease-in-out infinite;
}
.uploading .shadow {
  animation: shadow 0.7s ease-in-out infinite;
}
.uploading .arm-left,
.uploading .arm-right {
  animation: swing 0.35s ease-in-out infinite alternate;
}
.checking .lens {
  animation: search 2.4s ease-in-out infinite;
}
.checking .eyes {
  animation: look 2.4s ease-in-out infinite;
}
.waiting .body {
  animation: breathe 2.4s ease-in-out infinite;
}
.compressing .body {
  animation: squeeze 1s ease-in-out infinite;
}
.compressing .left {
  animation: push-left 1s ease-in-out infinite;
}
.compressing .right {
  animation: push-right 1s ease-in-out infinite;
}
.reading_text .eyes {
  animation: read 1.6s linear infinite;
}
.done .body {
  animation: hop 0.6s ease-in-out 4;
}
.confetti rect {
  opacity: 0;
  animation: fall 1.6s ease-in 2;
}

.current {
  font-size: 1.125rem;
  font-weight: 600;
}
/* Beside the text, which stays centred */
.dots {
  position: absolute;
  margin-left: 0.1em;
}
.dots i {
  font-style: normal;
  animation: dot 1.5s steps(1) infinite;
}
.dots i:nth-child(2) {
  animation-name: dot-2;
}
.dots i:nth-child(3) {
  animation-name: dot-3;
}
.bar {
  width: min(220px, 60vw);
  height: 6px;
  border-radius: 3px;
  overflow: hidden;
  background: color-mix(in srgb, currentColor 15%, transparent);
}
.bar span {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--p-primary-color);
  transition: width 0.2s;
}
.saved {
  font-size: 0.875rem;
  opacity: 0.7;
}
.steps {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 0.5rem 1.25rem;
  margin: 0.5rem 0 0;
  padding: 0;
  list-style: none;
  font-size: 0.875rem;
}
.steps li {
  display: flex;
  align-items: center;
  gap: 0.375rem;
}
.steps .next {
  opacity: 0.45;
}
.steps .now {
  color: var(--p-primary-color);
  font-weight: 600;
}
.steps .past i {
  color: var(--p-green-500);
}

@keyframes dot {
  0% {
    opacity: 0;
  }
  25% {
    opacity: 1;
  }
}
@keyframes dot-2 {
  0% {
    opacity: 0;
  }
  50% {
    opacity: 1;
  }
}
@keyframes dot-3 {
  0% {
    opacity: 0;
  }
  75% {
    opacity: 1;
  }
}
@keyframes hop {
  0%,
  100% {
    transform: translateY(0) scale(1.04, 0.95);
  }
  50% {
    transform: translateY(-16px) scale(0.98, 1.03);
  }
}
@keyframes shadow {
  50% {
    transform: scale(0.7);
  }
}
@keyframes swing {
  from {
    transform: rotate(-14deg);
  }
  to {
    transform: rotate(14deg);
  }
}
@keyframes wind {
  from {
    transform: translateX(10px);
    opacity: 0;
  }
  50% {
    opacity: 1;
  }
  to {
    transform: translateX(-14px);
    opacity: 0;
  }
}
@keyframes search {
  0%,
  100% {
    transform: translate(-20px, -16px);
  }
  30% {
    transform: translate(20px, -8px);
  }
  65% {
    transform: translate(4px, 34px);
  }
}
@keyframes look {
  0%,
  100% {
    transform: translate(-3px, -2px);
  }
  30% {
    transform: translate(3px, -1px);
  }
  65% {
    transform: translate(0, 3px);
  }
}
@keyframes breathe {
  50% {
    transform: scale(1.04, 0.95);
  }
}
@keyframes squeeze {
  0%,
  100% {
    transform: scale(1);
  }
  50% {
    transform: scale(0.72, 1.1);
  }
}
@keyframes push-left {
  50% {
    transform: translateX(34px);
  }
}
@keyframes push-right {
  50% {
    transform: translateX(-34px);
  }
}
@keyframes read {
  0% {
    transform: translateX(-4px);
  }
  80% {
    transform: translateX(4px);
  }
  100% {
    transform: translateX(-4px);
  }
}
@keyframes float {
  0% {
    transform: translateY(8px);
    opacity: 0;
  }
  50% {
    opacity: 1;
  }
  100% {
    transform: translateY(-12px);
    opacity: 0;
  }
}
@keyframes fall {
  0% {
    transform: translateY(0) rotate(0);
    opacity: 1;
  }
  100% {
    transform: translateY(150px) rotate(260deg);
    opacity: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .stage *,
  .dots i {
    animation: none !important;
  }
}
</style>
