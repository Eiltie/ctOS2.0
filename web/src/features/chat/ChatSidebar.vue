<script setup lang="ts">
/**
 * 对话模块的左侧栏。
 *
 * 结构（从上到下）：
 *   玩法切换（闲聊 / 角色扮演）
 *   会话列表
 *   当前会话的操作（记忆等）
 *
 * 为什么玩法切换放这里：
 *   它原本是顶栏下面单独的一条横栏，占掉了整整一行高度。
 *   玩法只属于「对话」模块，放进对话自己的侧栏最自然，
 *   主内容区也不用再为空出来的那一行让位置。
 */
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import ModeBar from '@/shared/components/ModeBar.vue'
import SessionList from './SessionList.vue'
import SessionActions from './SessionActions.vue'
import { CHAT_MODES } from '@/shared/lib/navigation'
import { chatStore } from './store'

const route = useRoute()
const { state } = chatStore

/**
 * 只在实际聊天页显示会话操作。
 * 角色选择页虽然也用这个侧栏，但那边没有「当前会话」。
 */
const showActions = computed(
  () => route.name === 'chat' && state.currentSessionId !== null,
)
</script>

<template>
  <ModeBar :modes="CHAT_MODES" />
  <SessionList />
  <SessionActions v-if="showActions" />
</template>
