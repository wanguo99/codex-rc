<script setup lang="ts">
import { ref, watch, computed } from 'vue'
import ReleaseInstall from './ReleaseInstall.vue'
import { version } from '../package.json'
import type { ApiSchema } from './api'
import type { useServiceUpdates } from './workspace/serviceUpdates'
const props = defineProps<{ updates: ReturnType<typeof useServiceUpdates> }>()
const current = computed(() => props.updates.status.value)
const draft = ref<ApiSchema<'UpdatePreferences'>>()
const saved = ref(false)
function reload() {
  const status = current.value
  if (status)
    draft.value = {
      source: status.source ?? 'github',
      channel: status.channel,
      period: status.period,
      strategy: status.strategy,
      revision: status.revision ?? null,
      confirmAutomatic: false,
    }
  saved.value = false
}
watch(
  current,
  () => {
    if (!draft.value) reload()
  },
  { immediate: true },
)
const sourceChanged = computed(
  () =>
    draft.value?.channel !== current.value?.channel ||
    draft.value?.source !== (current.value?.source ?? 'github'),
)
const stale = computed(() => (current.value?.revision ?? null) !== draft.value?.revision)
function changed() {
  saved.value = false
  if (!draft.value) return
  draft.value.confirmAutomatic = false
  if (draft.value.period === 'off' && draft.value.strategy === 'auto') draft.value.strategy = 'notify'
}
async function save() {
  if (!draft.value || stale.value) return
  if (await props.updates.refresh('configure', { ...draft.value })) {
    reload()
    saved.value = true
  }
}
</script>
<template>
  <div class="policy">
    <div class="policy-body">
      <p v-if="updates.error.value" class="error" role="alert">{{ updates.error.value }}</p>
      <div class="policy-actions">
        <strong>当前版本 v{{ version }}</strong>
        <button
          class="outline"
          :disabled="updates.active.value || sourceChanged"
          @click="updates.refresh('check')"
        >
          立即检查
        </button>
      </div>
      <template v-if="draft && current">
        <p class="muted small" role="status">
          <template v-if="sourceChanged">请先保存软件源和更新通道。</template>
          <template v-else-if="updates.checkMessage.value">{{ updates.checkMessage.value }}</template>
          <template v-else-if="current.error && !updates.outcome.value">{{ current.error }}</template>
          <template v-else-if="current.checkedAt && !updates.error.value">
            <span v-if="current.latest && current.source === 'local'"
              >本地构建 v{{ current.latest }} · {{ current.localCommit?.slice(0, 8) }}</span
            >
            <a
              v-else-if="current.latest"
              :href="'https://github.com/wanguo99/codex-rc/releases/tag/v' + current.latest"
              target="_blank"
              rel="noopener noreferrer"
              >发现新版 v{{ current.latest }} ↗</a
            >
            <span v-else>已是最新版本</span>
            · 上次检查 {{ new Date(current.checkedAt * 1000).toLocaleString() }}
          </template>
          <template v-else-if="!updates.error.value">尚未检查</template>
        </p>
        <ReleaseInstall v-if="updates.installing.value || !sourceChanged" :updates="updates" />
        <p v-if="current.managed" class="muted small">策略对整台服务器生效。</p>
        <p v-if="!current.configurable">请由服务所有者更新托管升级组件。</p>
        <template v-else>
          <fieldset :disabled="updates.active.value || stale">
            <label v-if="current.localAvailable || draft.source === 'local'"
              >软件源<select v-model="draft.source" @change="changed">
                <option value="github">GitHub</option>
                <option value="local" :disabled="!current.localAvailable">本地签名包</option>
              </select></label
            >
            <label
              >版本检测周期<select v-model="draft.period" @change="changed">
                <option value="daily">每天</option>
                <option value="weekly">每周</option>
                <option value="monthly">每月（30 天）</option>
                <option value="off">关闭检测</option>
              </select></label
            >
            <label
              >更新通道<select v-model="draft.channel" @change="changed">
                <option value="stable">正式版</option>
                <option value="preview">包含预发布版</option>
              </select></label
            >
            <label
              >升级操作<select v-model="draft.strategy" @change="changed">
                <option value="notify">提示但不自动升级</option>
                <option value="auto" :disabled="!current.managed || draft.period === 'off'">自动升级</option>
                <option value="ignore">忽略更新提示</option>
              </select></label
            >
            <label v-if="draft.strategy === 'auto'" class="confirm"
              ><input
                type="checkbox"
                v-model="draft.confirmAutomatic"
              />允许服务器在定期检查发现匹配的签名版本时自动安装并重启
              RC。网页和终端连接会中断，退出登录后授权仍有效。</label
            >
            <p v-else class="muted small">
              {{
                draft.period === 'off'
                  ? '停止定期检查。仍可手动检查。'
                  : draft.strategy === 'ignore'
                    ? '仍按周期检查，隐藏版本红点。'
                    : '发现新版时显示红点，由管理员决定何时升级。'
              }}
            </p>
          </fieldset>
        </template>
      </template>
      <p v-else-if="!updates.error.value">正在读取更新策略…</p>
      <slot />
    </div>
    <div v-if="draft && current?.configurable" class="policy-actions policy-save">
      <span role="status">{{ saved && !stale ? '更新策略已保存' : '' }}</span>
      <button v-if="stale" class="outline" @click="reload">设置已变更，重新读取</button>
      <button
        v-else
        class="primary"
        :disabled="updates.active.value || (draft.strategy === 'auto' && !draft.confirmAutomatic)"
        @click="save"
      >
        保存更新策略
      </button>
    </div>
  </div>
</template>
<style scoped>
.policy {
  display: flex;
  flex-direction: column;
  height: 100%;
  margin: 0;
}
.policy-save {
  flex: none;
  border-top: 1px solid var(--border);
  padding-top: 8px;
}
.policy-body {
  flex: 1;
  overflow: auto;
  overscroll-behavior: contain;
  align-content: start;
}
.policy-body,
fieldset {
  display: grid;
  gap: 8px;
  min-width: 0;
  border: 0;
  padding: 0;
  margin: 0;
}
.policy-body {
  padding: 2px 6px 10px 2px;
}
.policy p {
  margin: 0;
}
label,
.policy-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
select {
  padding: 6px 8px;
  background: var(--field-bg);
  color: var(--field-text);
  border: 1px solid var(--field-border);
  border-radius: 7px;
  min-width: 0;
  width: min(100%, 210px);
}
.confirm {
  display: grid;
  grid-template-columns: auto 1fr;
  align-items: start;
  line-height: 1.6;
}
.confirm input {
  margin-top: 5px;
}
@media (max-width: 660px) {
  select {
    width: 100%;
  }
}
@media (max-width: 660px), (pointer: coarse) {
  select,
  .policy-actions button {
    min-height: 44px;
  }
}
</style>
