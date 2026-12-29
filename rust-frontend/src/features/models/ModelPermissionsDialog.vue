<script setup lang="ts">
import { backdropDismiss } from '../../shared/browser/backdropDismiss'
import { useDialogFocus } from '../../shared/accessibility/dialogFocus'
import { useModelSettings, type ModelSettings } from './useModelSettings'

const props = defineProps<ModelSettings>()
const { trap } = useDialogFocus('dialog', () => props.returnTo)
const emit = defineEmits<{ close: [] }>()
const {
  model,
  effort,
  tier,
  options,
  profiles,
  currentProfile,
  selectedProfile,
  loading,
  saving,
  error,
  profileError,
  activeModel,
  efforts,
  supportedEffort,
  fastTier,
  fast,
  enabled,
  canProfile,
  chooseModel,
  save,
} = useModelSettings(props, () => emit('close'))
const backdropEvents = backdropDismiss(() => !saving.value && emit('close'))
</script>
<template>
  <div class="modal-scrim" v-on="backdropEvents">
    <section
      class="dialog model-permissions-dialog"
      ref="dialog"
      @keydown="trap"
      role="dialog"
      aria-modal="true"
      aria-label="模型与权限设置"
      @keydown.esc.stop.prevent="!saving && emit('close')"
    >
      <header class="dialog-header">
        <h2>模型与权限设置</h2>
        <button
          class="dialog-close icon-btn"
          :disabled="saving"
          aria-label="关闭模型与权限设置"
          @click="emit('close')"
        >
          ×
        </button>
      </header>
      <div class="dialog-body">
        <p class="small muted">设置仅作用于当前连接和会话的后续轮次。</p>
        <p v-if="loading" class="muted small">读取原生配置…</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <label
          >模型<select v-model="model" :disabled="loading || saving || !options.length" @change="chooseModel">
            <option value="">请选择模型</option>
            <option v-if="model && !activeModel" :value="model" disabled>
              {{ model }}{{ loading ? '' : '（目录未提供）' }}
            </option>
            <option v-for="m in options" :key="m.model" :value="m.model">
              {{ m.displayName || m.model }}
            </option>
          </select></label
        >
        <label
          >推理强度<select v-model="effort" :disabled="loading || saving || !efforts.length">
            <option v-if="!supportedEffort" :value="effort" disabled>
              {{ effort && !loading ? effort + '（当前值，目录未提供）' : effort || '默认' }}
            </option>
            <option v-for="e in efforts" :key="e.reasoningEffort" :value="e.reasoningEffort">
              {{ e.reasoningEffort }}
            </option>
          </select></label
        >
        <button
          class="outline"
          role="switch"
          aria-label="Fast"
          :aria-checked="!!fast"
          :disabled="!enabled || (!fastTier && !fast)"
          @click="tier = fast ? '' : (fastTier?.id ?? '')"
        >
          Fast {{ fast ? '开启' : '关闭' }}
        </button>
        <button class="primary" :disabled="!enabled || !activeModel" @click="save('model')">应用模型</button>
        <hr />
        <p class="small">当前权限模式：{{ currentProfile ?? thread.permissionProfile ?? '未知' }}</p>
        <p v-if="profileError" class="error small">{{ profileError }}</p>
        <label
          >后续轮次权限模式<select
            v-model="selectedProfile"
            :disabled="loading || saving || !profiles.length"
          >
            <option value="">请选择权限模式</option>
            <option v-for="p in profiles" :key="p.id" :value="p.id" :disabled="!p.allowed">
              {{ p.id }}{{ p.allowed ? '' : '（策略限制）' }}
            </option>
          </select></label
        >
        <p v-if="profiles.find((p) => p.id === selectedProfile)?.description" class="small muted">
          {{ profiles.find((p) => p.id === selectedProfile)?.description }}
        </p>
        <p v-if="!muted && (thread.needsAttention || thread.pendingUncertain)" class="small muted">
          请先处理实际待交互请求，无法通过更改权限跳过审批。
        </p>
        <button class="primary" :disabled="!canProfile" @click="save('profile')">应用权限模式</button>
      </div>
      <footer class="dialog-footer">
        <button class="outline" :disabled="saving" @click="emit('close')">关闭</button>
      </footer>
    </section>
  </div>
</template>
<style scoped>
.model-permissions-dialog {
  width: min(100%, 30rem);
}
.model-permissions-dialog .dialog-body {
  display: grid;
  gap: 9px;
}
.model-permissions-dialog hr {
  margin: 8px 0;
  border: 0;
  border-top: 1px solid var(--border);
}
.model-permissions-dialog label {
  display: grid;
  gap: 4px;
  min-width: 0;
}
.model-permissions-dialog select {
  font-size: 16px;
  width: 100%;
  max-width: 100%;
}
</style>
