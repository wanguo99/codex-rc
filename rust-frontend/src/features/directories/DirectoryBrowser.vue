<script setup lang="ts">
import { useDirectoryTree, type DirectoryTreeProps } from './useDirectoryTree'
import type { DirectorySelection } from '../../domain/lifecycle'

const props = defineProps<DirectoryTreeProps>()
const emit = defineEmits<{ select: [choice: DirectorySelection | null]; creating: [value: boolean] }>()
const {
  page,
  showHidden,
  visible,
  parent,
  editing,
  name,
  createError,
  loading,
  error,
  disabled,
  selectable,
  load,
  editName,
  cancel,
  createFolder,
  retry,
  more,
} = useDirectoryTree(
  props,
  (choice) => emit('select', choice),
  (value) => emit('creating', value),
)
</script>

<template>
  <div class="directory-browser">
    <div class="directory-navigation">
      <button class="outline" :disabled="disabled" @click="load(null)">主目录</button>
      <button
        class="outline"
        aria-label="返回上级目录"
        :disabled="disabled || !parent"
        @click="parent && load(parent.token)"
      >
        ↑ 上级
      </button>
      <button class="secondary" :disabled="disabled || !!error || !selectable || editing" @click="editName">
        新建目录
      </button>
    </div>
    <label class="hidden-toggle">
      <input v-model="showHidden" type="checkbox" :disabled="busy" />
      显示隐藏目录
    </label>
    <nav v-if="page" ref="breadcrumbs" class="breadcrumbs" aria-label="目录路径">
      <template v-for="(item, index) in page.breadcrumbs" :key="item.token">
        <span v-if="index" aria-hidden="true">›</span>
        <button
          :title="item.name"
          :disabled="disabled"
          :aria-current="index === page.breadcrumbs.length - 1 ? 'page' : undefined"
          @click="load(item.token)"
        >
          {{ item.name }}
        </button>
      </template>
    </nav>
    <output v-if="page" class="directory-path mono" aria-label="当前目录">{{ page.cwd }}</output>
    <form v-if="editing" class="new-folder" @submit.prevent="createFolder" @keydown.esc.stop="cancel">
      <input
        ref="nameInput"
        v-model="name"
        aria-label="目录名称"
        placeholder="输入目录名称"
        maxlength="255"
        autocomplete="off"
        :disabled="disabled"
      />
      <button type="button" class="outline" :disabled="disabled" @click="cancel">取消</button>
      <button class="primary" type="submit" :disabled="disabled || !name.trim()">创建</button>
    </form>
    <p v-if="createError" role="alert" class="error">{{ createError }}</p>
    <p v-if="loading" class="muted small" role="status">
      {{ editing ? '正在创建目录…' : '正在读取服务器目录…' }}
    </p>
    <div v-else-if="error" class="directory-error" role="alert">
      <span class="error">{{ error }}</span>
      <button class="outline" :disabled="disabled" @click="retry">重试</button>
    </div>
    <p v-else-if="page && !selectable" class="muted small">请选择下一级目录。</p>
    <div ref="entries" class="directory-list" :aria-busy="loading" tabindex="-1">
      <template v-if="page">
        <p v-if="!visible.length && !loading && !error" class="muted small">
          {{ page.items.length ? '当前仅有隐藏目录。' : '没有子目录。' }}
        </p>
        <button
          v-for="item in visible"
          :key="item.name"
          class="directory-entry"
          :disabled="disabled"
          @click="load(item.token)"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
            <path d="M3 7V5a1 1 0 0 1 1-1h5l3 3h8a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z" />
          </svg>
          <bdi>{{ item.name }}</bdi>
          <span aria-hidden="true">›</span>
        </button>
        <button
          v-if="page.nextCursor && !error"
          class="outline directory-more"
          :disabled="disabled"
          @click="more"
        >
          加载更多目录
        </button>
      </template>
    </div>
  </div>
</template>

<style scoped>
.new-folder {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  gap: 6px;
}
.new-folder input {
  min-width: 0;
  width: 100%;
}
.new-folder p {
  grid-column: 1/-1;
}
.directory-browser {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 7px;
  font-size: 14px;
}
.hidden-toggle,
.directory-navigation,
.directory-error,
.breadcrumbs,
.directory-entry {
  display: flex;
  align-items: center;
  gap: 7px;
}
.hidden-toggle {
  width: fit-content;
  min-height: 32px;
  cursor: pointer;
}
.directory-navigation {
  flex-wrap: wrap;
}
.directory-navigation .secondary,
.directory-error button {
  margin-left: auto;
  flex: none;
}
.breadcrumbs {
  overflow-x: auto;
  white-space: pre;
  color: var(--muted);
  gap: 2px;
}
.breadcrumbs button {
  flex: none;
  max-width: min(55%, 14rem);
  overflow: hidden;
  text-overflow: ellipsis;
  padding: 6px;
  color: var(--chat-link);
  border-radius: 6px;
}
.breadcrumbs button[aria-current] {
  color: var(--text);
  font-weight: 650;
}
.directory-path {
  max-height: 4.5em;
  overflow: auto;
  color: var(--muted);
  font-size: 12px;
  white-space: pre-wrap;
}
.directory-list {
  height: clamp(130px, 32dvh, 288px);
  overflow: auto;
  border: 1px solid var(--border);
  border-radius: 9px;
  padding: 4px;
}
.directory-list p {
  text-align: center;
  padding: 20px 8px;
}
.directory-entry {
  width: 100%;
  padding: 8px;
  min-height: 42px;
  border-radius: 6px;
  text-align: left;
  white-space: pre-wrap;
}
.directory-entry svg {
  flex: none;
  color: var(--chat-link);
  width: 19px;
}
.directory-entry span {
  margin-left: auto;
  color: var(--muted);
  font-size: 18px;
}
.directory-entry:hover:not(:disabled),
.breadcrumbs button:hover:not(:disabled) {
  background: var(--accent-bg);
}
.directory-more {
  width: 100%;
}
</style>
