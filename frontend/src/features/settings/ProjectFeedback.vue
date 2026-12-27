<script setup lang="ts">
import { ref } from 'vue'
import { version } from '../../../package.json'
import { copyText } from '../../clipboard'

const repository = 'https://github.com/wanguo99/codex-rc'
const links = [
  ['提交问题', '/issues/new/choose', 'M12 5v14M5 12h14'],
  ['查看已有问题', '/issues', 'M4 5h16v12H9l-5 4zM8 9h8M8 13h5'],
  ['更新日志', '/releases', 'M5 3h14v18H5zM9 8h6M9 12h6M9 16h3'],
  ['GitHub 仓库', '', 'M14 4h6v6M20 4l-9 9M10 5H4v15h15v-6'],
] as const

function browser(ua: string) {
  if (/Edg/.test(ua)) return 'Edge'
  if (/Firefox|FxiOS/.test(ua)) return 'Firefox'
  if (/Chrome|CriOS|Chromium/.test(ua)) return 'Chrome'
  if (/Safari/.test(ua)) return 'Safari'
  return '其他'
}
function system(ua: string) {
  if (/iPhone|iPad|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1))
    return 'iOS'
  if (/Android/.test(ua)) return 'Android'
  if (/Windows/.test(ua)) return 'Windows'
  if (/Macintosh/.test(ua)) return 'macOS'
  if (/Linux/.test(ua)) return 'Linux'
  return '其他'
}
const info = [
  'Codex RC v' + version,
  '浏览器：' + browser(navigator.userAgent),
  '系统：' + system(navigator.userAgent),
].join('\n')
const result = ref('')
async function copy() {
  result.value = (await copyText(info)) ? '已复制诊断信息' : '复制失败，请展开预览手动复制'
}
</script>

<template>
  <div role="group" aria-label="项目与反馈" class="feedback">
    <h3>项目与反馈</h3>
    <div class="links">
      <a
        v-for="[name, path, icon] in links"
        :key="path"
        :href="repository + path"
        target="_blank"
        rel="noopener noreferrer"
      >
        <svg
          aria-hidden="true"
          viewBox="0 0 24 24"
          width="15"
          height="15"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path :d="icon" />
        </svg>
        {{ name }}
      </a>
    </div>
    <p>GitHub 问题公开可见，请勿粘贴凭据、会话内容或未脱敏截图。安全漏洞请私下报告。</p>
    <details>
      <summary>预览诊断信息</summary>
      <pre>{{ info }}</pre>
    </details>
    <button type="button" class="outline" @click="copy">复制诊断信息</button>
    <span role="status">{{ result }}</span>
  </div>
</template>

<style scoped>
.feedback {
  display: grid;
  gap: 10px;
  border-top: 1px solid var(--field-border);
  padding-top: 14px;
  min-width: 0;
}
h3,
p,
pre {
  margin: 0;
}
.links {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 114px), 1fr));
  gap: 8px;
}
a {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-height: 44px;
  font-size: 12px;
  text-decoration: none;
  border: 1px solid var(--field-border);
  border-radius: 9px;
  background: var(--field-bg);
  color: var(--field-text);
}
.links svg {
  width: 15px;
  height: 15px;
}
a:first-child,
a:hover {
  color: var(--accent);
  border-color: currentColor;
}
p,
summary,
span {
  font-size: 12px;
  color: var(--muted);
  line-height: 1.55;
}
summary {
  cursor: pointer;
}
pre {
  padding: 8px 0;
  white-space: pre-wrap;
  user-select: text;
}
</style>
