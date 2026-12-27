<script setup lang="ts">
import { computed, ref } from 'vue'

const props = defineProps<{
  mode: 'read' | 'command' | 'system'
  modifier: string
  disabled: boolean
}>()
const emit = defineEmits<{
  change: [mode: 'read' | 'command' | 'system']
  press: [key: string]
}>()

// Only the key layout lives here. The active PTY owns the command line and cursor.
const symbols = ref(false)
const shift = ref(false)
const more = ref(false)
const rows = computed(() => {
  if (symbols.value)
    return shift.value ? ['[]{}<>^%+=', '_~\\|:;`#$', '?!&*(),"'] : ['1234567890', '#":;()$&@', ".,?!'|_="]
  return shift.value ? ['QWERTYUIOP', 'ASDFGHJKL', 'ZXCVBNM.'] : ['qwertyuiop', 'asdfghjkl', 'zxcvbnm.']
})
const shortcuts = {
  read: ['Esc', 'Tab', '↑', '↓', '回车', '命令键盘', '系统键盘'],
  command: ['Esc', 'Tab', 'Ctrl', '←', '↑', '↓', '→'],
  system: ['Esc', 'Tab', 'Ctrl', '↑', '↓', '回车', '命令键盘'],
}
const extra = computed(() =>
  props.mode === 'system' ? ['Ctrl+C', 'Alt', '←', '→', 'Home', 'End'] : ['Ctrl+C', 'Alt', 'Home', 'End'],
)
function toggleSymbols() {
  symbols.value = !symbols.value
  shift.value = false
}
function toggleMore() {
  if (more.value && props.modifier === 'Alt') emit('press', 'Alt')
  more.value = !more.value
}
function press(key: string) {
  if (key === '命令键盘') return emit('change', 'command')
  if (key === '系统键盘') return emit('change', 'system')
  emit('press', key)
  if (!symbols.value && key.length === 1 && !'←↑↓→'.includes(key)) shift.value = false
}
</script>
<template>
  <div
    class="terminal-keyboard"
    role="group"
    aria-label="终端按键"
    :class="mode"
    @pointerdown.prevent
    @mousedown.prevent
  >
    <div v-if="more" class="aux">
      <button
        v-for="key in extra"
        :key="key"
        type="button"
        :disabled="disabled"
        :aria-pressed="key === 'Alt' ? modifier === key : undefined"
        @click="press(key)"
      >
        {{ key }}
      </button>
    </div>
    <div class="aux">
      <button
        v-for="key in shortcuts[mode]"
        :key="key"
        type="button"
        :class="{ switcher: key.endsWith('键盘') }"
        :disabled="disabled"
        :aria-pressed="key === 'Ctrl' ? modifier === key : undefined"
        @click="press(key)"
      >
        {{ key }}
      </button>
      <template v-if="mode !== 'read'">
        <button
          type="button"
          aria-label="更多按键"
          :aria-expanded="more"
          :disabled="disabled"
          @click="toggleMore"
        >
          ⋯
        </button>
        <button type="button" aria-label="收起键盘" class="fold" @click="emit('change', 'read')">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <rect x="2" y="3" width="20" height="12" rx="2" />
            <path d="M6 7h.1M10 7h.1M14 7h.1M18 7h.1M8 11h8M8.5 18l3.5 3 3.5-3" />
          </svg>
        </button>
      </template>
    </div>
    <div v-if="mode === 'command'" class="keys">
      <div v-for="(row, i) in rows" :key="i" class="line">
        <button
          v-if="i === 2"
          type="button"
          class="special"
          :aria-label="symbols ? '更多符号' : '大写'"
          :aria-pressed="shift"
          :disabled="disabled"
          @click="shift = !shift"
        >
          {{ symbols ? '#+' : '⇧' }}
        </button>
        <button v-for="key in row" :key="key" type="button" :disabled="disabled" @click="press(key)">
          {{ key }}
        </button>
        <button
          v-if="i === 2"
          type="button"
          class="special"
          aria-label="退格"
          :disabled="disabled"
          @click="press('退格')"
        >
          ⌫
        </button>
      </div>
      <div class="line bottom">
        <button type="button" class="special" :disabled="disabled" @click="toggleSymbols">
          {{ symbols ? 'ABC' : '123' }}
        </button>
        <button type="button" :disabled="disabled" @click="press('/')">/</button>
        <button type="button" :disabled="disabled" @click="press('-')">-</button>
        <button type="button" class="space" :disabled="disabled" @click="press(' ')">空格</button>
        <button type="button" class="special switcher" :disabled="disabled" @click="emit('change', 'system')">
          系统键盘
        </button>
        <button type="button" class="enter" :disabled="disabled" @click="press('回车')">回车</button>
      </div>
    </div>
  </div>
</template>
<style scoped>
.terminal-keyboard {
  flex: none;
  user-select: none;
  -webkit-user-select: none;
  background: #192330;
  --key-height: clamp(32px, 10dvh, 45px);
}
.aux,
.line {
  display: flex;
}
button {
  min-width: 0;
  flex: 1;
  height: var(--key-height);
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: 500 14px system-ui;
  white-space: nowrap;
  touch-action: manipulation;
  -webkit-tap-highlight-color: transparent;
}
button:disabled {
  opacity: 0.55;
}
.switcher,
.fold {
  color: #69e6ed;
}
button.switcher {
  flex: 1.9;
  min-width: 62px;
}
.read .switcher + .switcher {
  border-left: 1px solid #455362;
}
.fold svg {
  width: 22px;
  vertical-align: middle;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.keys {
  padding: 2px;
  background: #111c2b;
}
.line:nth-child(2) {
  padding-inline: 5%;
}
.line button {
  background: #314156;
  border: solid #111c2b;
  border-width: 2px;
  border-radius: 9px;
  font-size: 19px;
  font-weight: 400;
}
.line .special {
  background: #223146;
  font-size: 16px;
}
.bottom button {
  font-size: 14px;
}
.bottom .space {
  flex: 1.8;
}
.bottom .enter {
  flex: 1.4;
  background: #49dbe7;
  color: #08292e;
}
button[aria-pressed='true'],
button[aria-expanded='true'],
button:enabled:active {
  background: #8de4c2;
  color: #101721;
}
button:focus-visible {
  outline: 2px solid #8de4c2;
  outline-offset: -2px;
}
@media (max-width: 359px) {
  button,
  .bottom button {
    font-size: 13px;
  }
}
</style>
