<script setup lang="ts">
/**
 * 侧栏底部的会话操作。
 *
 * 这些入口原本放在对话区顶部的标题栏里，但那一栏占地方、
 * 信息又和左侧当前会话重复，所以整条去掉，低频操作挪到侧栏底部。
 *
 * 两类操作：
 *   普通闲聊 → 会话记忆（这段对话被压缩后的摘要，可看可清）
 *   角色会话 → 角色档案 / 角色记忆 / 换个角色
 *
 * 为什么只在这里出现：
 *   它们都是「当前会话」的操作。没有选中会话时没有任何可操作对象。
 */
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { chatStore } from './store'
import { roleplayStore } from './roleplay/store'

const router = useRouter()
const { state } = chatStore

/** 当前是不是角色会话 */
const isRoleChat = computed(() => Boolean(state.activeRoleId))

function openSessionMemory() {
  void chatStore.openMemory(state.currentSessionId)
}

function openRoleProfile() {
  if (!state.activeRoleId) return
  void roleplayStore.openProfile(state.activeRoleId)
}

function openRoleMemory() {
  if (!state.activeRoleId) return
  void roleplayStore.openMemory(state.activeRoleId)
}

/** 离开角色会话，回到普通闲聊并回到角色选择页 */
function leaveRole() {
  roleplayStore.leaveRole()
  chatStore.setActiveRole(null)
  chatStore.newChat()
  void router.push({ name: 'chat-roles' })
}
</script>

<template>
  <div class="session-actions">
    <template v-if="isRoleChat">
      <button type="button" class="session-action" @click="openRoleProfile">
        角色档案
      </button>
      <button type="button" class="session-action" @click="openRoleMemory">
        角色记忆
      </button>
      <button type="button" class="session-action" @click="leaveRole">
        换个角色
      </button>
    </template>

    <button
      v-else
      type="button"
      class="session-action"
      title="查看模型对这段对话记住的摘要"
      @click="openSessionMemory"
    >
      会话记忆
    </button>
  </div>
</template>

<style scoped>
.session-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2px;
  padding: 8px var(--s-3);
  border-top: 1px solid var(--c-line);
  flex-shrink: 0;
}

.session-action {
  padding: 5px 9px;
  border-radius: var(--r-sm);
  font-size: var(--f-xs);
  color: var(--c-text-2);
  transition:
    background var(--t-fast) var(--ease-soft),
    color var(--t-fast) var(--ease-soft);
}

.session-action:hover {
  background: var(--c-bg-soft);
  color: var(--c-text);
}
</style>
