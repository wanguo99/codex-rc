<script setup lang="ts">
import type { useAdministration } from './useAdministration'

const { model } = defineProps<{ model: ReturnType<typeof useAdministration> }>()
const {
  props: access,
  userTab,
  users,
  busy,
  loading,
  locked,
  error,
  unavailable,
  changeRole,
  selectUserAction,
  hasOtherReadyAdmin,
  canToggleAccount,
  canResetAccount,
  canDeleteAccount,
  canChangeRole,
  canIssueRecovery,
  resetUser,
  temporaryPassword,
  startReset,
  forceTemporaryPassword,
  username,
  password,
  createMode,
  createRole,
  clearCredentials,
  createUser,
  inviteDuration,
  inviteDurations,
  secret,
  hideSecret,
  secretIsLink,
  secretExpiry,
  shareLink,
  copySecret,
  copied,
  visibleTickets,
  revokeTicket,
} = model
</script>
<template>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
  <p v-if="unavailable.length" class="muted" role="status">
    当前服务暂不支持读取{{ unavailable.join('、') }}，凭据列表可能不完整。
  </p>
  <p v-if="loading" class="muted" role="status">正在读取…</p>
  <template v-if="userTab === 'list'">
    <p v-if="!loading && !error && !users.length" class="muted">暂无用户。</p>
    <div v-if="users.length" class="user-table-wrap">
      <table class="user-table">
        <colgroup>
          <col class="user-name-column" />
          <col class="user-role-column" />
          <col />
        </colgroup>
        <thead>
          <tr>
            <th scope="col">用户名</th>
            <th scope="col">权限</th>
            <th scope="col">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="user in users" :key="user.id">
            <th scope="row">
              <strong>{{ user.username }}</strong>
              <p class="muted small user-state">
                {{ user.departed ? '已离职' : user.enabled ? '已启用' : '已禁用' }}
                <template v-if="user.enabled && user.mustChangePassword"> · 下次登录须改密</template>
              </p>
            </th>
            <td>
              <select
                class="user-role-select"
                :aria-label="user.username + ' 的权限'"
                :value="user.platformRole"
                :disabled="locked || !canChangeRole(user)"
                :title="
                  canChangeRole(user)
                    ? undefined
                    : !user.enabled || user.departed
                      ? '账号未启用'
                      : user.platformRole === 'admin'
                        ? '至少保留一名已完成密码设置的启用管理员'
                        : '该用户须先完成初始密码设置'
                "
                @change="changeRole(user, $event)"
              >
                <option value="user">普通用户</option>
                <option value="admin">平台管理员</option>
              </select>
            </td>
            <td>
              <select
                class="user-role-select user-action-select"
                :aria-label="user.username + ' 的操作'"
                :value="''"
                :disabled="locked || user.departed"
                :title="
                  user.platformRole === 'admin' && !hasOtherReadyAdmin(user)
                    ? '至少保留一名已完成密码设置的启用管理员'
                    : undefined
                "
                @change="selectUserAction(user, $event)"
              >
                <option value="">操作</option>
                <option value="toggle" :disabled="!canToggleAccount(user)">
                  {{ user.enabled ? '禁用' : '启用' }}
                </option>
                <option v-if="access.canOffboard" value="delete" :disabled="!canDeleteAccount(user)">
                  删除账号
                </option>
                <option v-if="access.accountTickets" value="recovery" :disabled="!canIssueRecovery(user)">
                  签发恢复码
                </option>
                <option v-if="access.accountRecovery" value="reset" :disabled="!canResetAccount(user)">
                  重设临时密码
                </option>
              </select>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <form v-if="resetUser" class="user-form" @submit.prevent="forceTemporaryPassword">
      <h3>重设 {{ resetUser.username }} 的临时密码</h3>
      <label
        >新临时密码<input
          v-model="temporaryPassword"
          type="password"
          autocomplete="new-password"
          required
          minlength="12"
          maxlength="256"
      /></label>
      <p class="muted small">重设会撤销旧设备登录和找回凭据。用户下次登录必须修改密码。</p>
      <button class="primary" :disabled="busy">重设密码</button>
      <button type="button" class="outline" :disabled="busy" @click="startReset(null)">取消</button>
    </form>
  </template>
  <form v-else class="user-form" @submit.prevent="createUser">
    <label
      >用户角色<select v-model="createRole" :disabled="createMode === 'invite'" @change="clearCredentials">
        <option value="user">普通用户</option>
        <option value="admin">平台管理员</option>
      </select></label
    >
    <label v-if="access.accountTickets"
      >开户方式<select v-model="createMode" @change="clearCredentials">
        <option v-if="!access.randomPassword" value="manual">指定初始密码</option>
        <option value="random">随机初始密码</option>
        <option value="invite" :disabled="createRole === 'admin'">定向邀请</option>
      </select></label
    >
    <template v-if="createMode === 'invite'">
      <label
        >邀请有效时长<select v-model="inviteDuration">
          <option v-for="duration in inviteDurations" :key="duration.seconds" :value="duration.seconds">
            {{ duration.label }}
          </option>
        </select></label
      >
      <p class="muted small">邀请仅用于普通账号开户，注册完成后可由管理员调整角色。</p>
    </template>
    <label
      >用户名<input
        v-model="username"
        autocomplete="off"
        :required="createMode !== 'invite'"
        maxlength="40"
        :placeholder="createMode === 'invite' ? '留空则由受邀者自行设置' : '输入用户名'"
    /></label>
    <label v-if="createMode === 'manual'">
      初始密码<input
        v-model="password"
        type="password"
        autocomplete="new-password"
        required
        minlength="12"
        maxlength="256"
      />
    </label>
    <button
      class="primary"
      :disabled="
        busy ||
        (createMode !== 'invite' && !username.trim()) ||
        (createMode === 'manual' && password.length < 12)
      "
    >
      {{ createMode === 'invite' ? '创建邀请' : '创建用户' }}
    </button>
  </form>
  <div v-if="secret" class="user-form">
    <label
      >{{ secretIsLink ? '单次注册链接' : '请私下交给该用户（仅显示一次）' }}
      <input readonly :value="secret" @focus="($event.target as HTMLInputElement).select()" />
    </label>
    <p v-if="secretExpiry" class="muted small">有效至 {{ new Date(secretExpiry * 1000).toLocaleString() }}</p>
    <div class="invite-actions">
      <button v-if="secretIsLink" class="outline" @click="shareLink">分享注册链接</button>
      <button class="outline" @click="copySecret()">
        {{ copied ? '已复制' : secretIsLink ? '复制链接' : '复制凭据' }}
      </button>
      <button class="outline" @click="hideSecret">隐藏</button>
    </div>
  </div>
  <h3 v-if="visibleTickets.length">{{ userTab === 'create' ? '待使用邀请' : '待使用恢复码' }}</h3>
  <article v-for="ticket in visibleTickets" :key="ticket.id" class="ticket-row">
    <div>
      {{ ticket.username || '由受邀者设置用户名' }} · {{ ticket.purpose === 'invite' ? '邀请' : '恢复' }} ·
      有效至
      {{ new Date(ticket.expiresAt * 1000).toLocaleString() }}
    </div>
    <button class="outline" :disabled="busy" @click="revokeTicket(ticket.id)">撤销凭据</button>
  </article>
</template>

<style scoped>
.user-form {
  display: grid;
  gap: 12px;
}
.invite-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.ticket-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 9px;
  background: var(--surface);
  overflow-wrap: anywhere;
}
.user-table-wrap {
  min-width: 0;
  border: 1px solid var(--border);
  border-radius: 9px;
  overflow: hidden;
}
.user-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  text-align: left;
  background: var(--panel);
}
.user-name-column {
  width: 27%;
}
.user-role-column {
  width: 27%;
}
.user-table th,
.user-table td {
  padding: 9px 10px;
  vertical-align: middle;
  overflow-wrap: anywhere;
}
.user-table thead th {
  font-size: 12px;
  color: var(--muted);
  background: var(--chat-table-bg);
  border-bottom: 1px solid var(--border);
}
.user-table tbody tr + tr {
  border-top: 1px solid var(--border);
}
.user-table tbody tr:hover {
  background: var(--accent-bg);
}
.user-table tbody th {
  font-weight: normal;
}
.user-state {
  margin: 4px 0 0;
}
.user-role-select {
  width: 100%;
  min-width: 0;
  padding: 6px 3px;
  font-size: 12px;
}
.user-action-select {
  max-width: 160px;
}
@media (max-width: 520px) {
  .user-name-column {
    width: 29%;
  }
  .user-role-column {
    width: 34%;
  }
  .user-table th,
  .user-table td {
    padding: 7px 4px;
  }
}
.user-form {
  max-width: 360px;
}
.user-form label {
  display: grid;
  gap: 4px;
}
.user-form input {
  min-width: 0;
  width: 100%;
}
</style>
