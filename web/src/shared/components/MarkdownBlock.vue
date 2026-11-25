<script setup lang="ts">
/**
 * 把模型输出的 Markdown 渲染成「让人看得下去」的东西。
 *
 * 出行和对话的回答经常是长段文字，一屏下来眼睛很累。
 * 这个组件把其中的表格、列表、小标题渲染出来，长文就会变成
 * 「一段话 + 一张表 + 几条要点」，扫读快得多。
 *
 * 关键设计：**能不能不用就不调用它**。
 * 调用方先用 hasRichSyntax() 判断，纯文字直接按 pre-wrap 渲染，
 * 省掉解析开销，也避免模型偶然打一个 `-` 就被拆成列表。
 */
import { computed } from 'vue'
import {
  cleanTableArtifacts,
  hasRichSyntax,
  parseInline,
  parseMarkdown,
  type InlineNode,
} from '@/shared/lib/markdown'

const props = defineProps<{
  text: string
  /** 流式输出中：不显示高度动画，避免每帧重排 */
  streaming?: boolean
}>()

/**
 * 先清掉模型留下的表格残渣，再判断要不要走结构渲染。
 * （「五点就天黑。|」这种末尾孤立的竖线，清掉之后就是普通段落）
 */
const cleaned = computed(() => cleanTableArtifacts(props.text))

/** 有没有可渲染的结构；没有就让调用方按纯文本处理 */
const rich = computed(() => hasRichSyntax(cleaned.value))

const blocks = computed(() => (rich.value ? parseMarkdown(cleaned.value) : []))

defineExpose({ rich })

/** 给表格单元格用 */
function inline(text: string): InlineNode[] {
  return parseInline(text)
}
</script>

<template>
  <div v-if="rich" class="md" :class="{ 'md--streaming': streaming }">
    <template v-for="(block, index) in blocks" :key="index">
      <!-- 小标题：比正文略重，不放大（气泡里放大标题很吵） -->
      <div
        v-if="block.type === 'heading'"
        class="md-heading"
        :class="`md-heading--${block.level}`"
      >
        <template v-for="(node, k) in inline(block.text)" :key="k">
          <strong v-if="node.type === 'strong'">{{ node.text }}</strong>
          <code v-else-if="node.type === 'code'" class="md-code">{{ node.text }}</code>
          <template v-else>{{ node.text }}</template>
        </template>
      </div>

      <!-- 分隔线 -->
      <hr v-else-if="block.type === 'divider'" class="md-hr" />

      <!-- 代码块：出行场景几乎用不到，保留是为了模型偶尔给坐标/JSON -->
      <pre v-else-if="block.type === 'code'" class="md-pre">{{ block.text }}</pre>

      <!-- 表格 -->
      <div v-else-if="block.type === 'table'" class="md-table-wrap">
        <table class="md-table">
          <thead>
            <tr>
              <th v-for="(cell, c) in block.header" :key="c">
                <template v-for="(node, k) in inline(cell)" :key="k">
                  <strong v-if="node.type === 'strong'">{{ node.text }}</strong>
                  <code v-else-if="node.type === 'code'" class="md-code">{{
                    node.text
                  }}</code>
                  <template v-else>{{ node.text }}</template>
                </template>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, r) in block.rows" :key="r">
              <!--
                行数对齐表头。模型偶尔会少写或多写一列，
                这里补齐/截断，避免表格错位得很难看。
              -->
              <td v-for="(_, c) in block.header" :key="c">
                <template v-for="(node, k) in inline(row[c] ?? '')" :key="k">
                  <strong v-if="node.type === 'strong'">{{ node.text }}</strong>
                  <code v-else-if="node.type === 'code'" class="md-code">{{
                    node.text
                  }}</code>
                  <template v-else>{{ node.text }}</template>
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- 列表 -->
      <component
        :is="block.ordered ? 'ol' : 'ul'"
        v-else-if="block.type === 'list'"
        class="md-list"
        :class="{ 'md-list--ordered': block.ordered }"
      >
        <li v-for="(item, k) in block.items" :key="k">
          <template v-for="(node, j) in inline(item)" :key="j">
            <strong v-if="node.type === 'strong'">{{ node.text }}</strong>
            <code v-else-if="node.type === 'code'" class="md-code">{{ node.text }}</code>
            <template v-else>{{ node.text }}</template>
          </template>
        </li>
      </component>

      <!-- 段落 -->
      <p v-else-if="block.type === 'paragraph'" class="md-p">
        <template v-for="(node, k) in inline(block.text)" :key="k">
          <strong v-if="node.type === 'strong'">{{ node.text }}</strong>
          <code v-else-if="node.type === 'code'" class="md-code">{{ node.text }}</code>
          <template v-else>{{ node.text }}</template>
        </template>
      </p>
    </template>
  </div>

  <!-- 没有结构：原样显示，保留换行（和以前的行为一致） -->
  <div v-else class="md-plain">{{ cleaned }}</div>
</template>

<style scoped>
.md {
  font-size: var(--f-md);
  line-height: var(--lh-relaxed);
  color: var(--c-text);
  word-break: break-word;
}

/* ---------- 段落 ---------- */
.md-p {
  /* 段落之间留白，别挤成一坨 */
  margin: 0 0 var(--s-3);
  white-space: pre-wrap;
}

.md-p:last-child {
  margin-bottom: 0;
}

/* ---------- 小标题 ----------
   气泡里不适合放大字号，用「稍粗 + 上间距」区分层级就够了 */
.md-heading {
  font-weight: 650;
  margin: var(--s-4) 0 var(--s-2);
  color: var(--c-text);
}

.md-heading:first-child {
  margin-top: 0;
}

.md-heading--1 {
  font-size: var(--f-md);
}

.md-heading--2 {
  font-size: var(--f-md);
}

/* 三级以下：退回普通字重，只靠颜色区分 */
.md-heading--3,
.md-heading--4 {
  font-size: var(--f-base);
  font-weight: 600;
  color: var(--c-text-2);
}

/* ---------- 列表 ---------- */
.md-list {
  margin: 0 0 var(--s-3);
  padding-left: 1.35em;
}

.md-list:last-child {
  margin-bottom: 0;
}

.md-list li {
  margin-bottom: 3px;
}

.md-list li:last-child {
  margin-bottom: 0;
}

/* 无序列表的圆点小一号，不然在一堆汉字里很抢眼 */
.md-list:not(.md-list--ordered) {
  list-style: none;
  padding-left: 1.1em;
}

.md-list:not(.md-list--ordered) > li {
  position: relative;
}

.md-list:not(.md-list--ordered) > li::before {
  content: '';
  position: absolute;
  left: -0.85em;
  top: 0.72em;
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--c-text-3);
}

/* 有序列表的数字用弱一点的颜色，别和正文抢 */
.md-list--ordered {
  list-style: decimal;
}

.md-list--ordered > li::marker {
  color: var(--c-text-3);
  font-variant-numeric: tabular-nums;
}

/* ---------- 表格 ----------
   表格是这次的重点：宽了要能横向滚，别把气泡撑爆 */
.md-table-wrap {
  margin: var(--s-3) 0;
  overflow-x: auto;
  /* 圆角 + 边框，让它看起来是一张卡片而不是一堆格子 */
  border: 1px solid var(--c-line);
  border-radius: var(--r-md);
  background: var(--c-bg);
  -webkit-overflow-scrolling: touch;
}

.md-table-wrap:first-child {
  margin-top: 0;
}

.md-table-wrap:last-child {
  margin-bottom: 0;
}

.md-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--f-base);
  line-height: var(--lh-normal);
}

.md-table th,
.md-table td {
  padding: 8px 12px;
  text-align: left;
  vertical-align: top;
  /* 数字和日期对不齐会显得很乱 */
  font-variant-numeric: tabular-nums;
}

.md-table th {
  font-weight: 600;
  color: var(--c-text-2);
  background: var(--c-bg-soft);
  /* 表头下边线用稍深一档，和行线区分开 */
  border-bottom: 1px solid var(--c-line-strong);
  white-space: nowrap;
}

.md-table td {
  border-top: 1px solid var(--c-line);
  color: var(--c-text);
}

.md-table tbody tr:first-child td {
  border-top: none;
}

/* 行悬停：方便横向对齐着看同一行的数据 */
.md-table tbody tr:hover td {
  background: var(--c-bg-soft);
}

/* 单元格内容也保留换行（模型可能在格子里写两行） */
.md-table td {
  white-space: pre-wrap;
}

/* ---------- 其它 ---------- */
.md-code {
  padding: 1px 5px;
  border-radius: var(--r-sm);
  background: var(--c-bg-hover);
  font-family: var(--f-mono, ui-monospace, monospace);
  font-size: 0.92em;
  color: var(--c-text-2);
}

.md-pre {
  margin: var(--s-3) 0;
  padding: 10px 12px;
  border-radius: var(--r-md);
  background: var(--c-bg-soft);
  overflow-x: auto;
  font-family: var(--f-mono, ui-monospace, monospace);
  font-size: var(--f-sm);
  line-height: var(--lh-normal);
  white-space: pre;
}

.md-hr {
  height: 1px;
  margin: var(--s-4) 0;
  border: none;
  background: var(--c-line);
}

/* 纯文本：和以前一样 */
.md-plain {
  font-size: var(--f-md);
  line-height: var(--lh-relaxed);
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--c-text);
}

/* ---------- 窄屏 ----------
   手机上表格很容易超出，横向滚动是唯一可行解。
   给一点渐变提示，让人知道右边还有内容。 */
@media (max-width: 768px) {
  .md-table {
    font-size: var(--f-sm);
  }

  .md-table th,
  .md-table td {
    padding: 7px 10px;
  }

  /* 手机上表头不换行会让列被撑得很宽，允许换行 */
  .md-table th {
    white-space: normal;
  }
}
</style>
