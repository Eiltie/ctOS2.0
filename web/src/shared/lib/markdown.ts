/**
 * 一个够用的 Markdown 子集解析器。
 *
 * 为什么自己写而不装 markdown-it / marked：
 *   · 只需要 6 种结构：标题、段落、无序/有序列表、表格、加粗、代码
 *   · 模型输出的表格和列表格式很规整，不需要完整的 CommonMark
 *   · 项目现在前端只有 vue + vue-router，为一个渲染加 30KB 依赖不划算
 *
 * 刻意不支持的东西（模型也不该输出）：
 *   · HTML 标签 —— 一律当纯文本，避免 XSS
 *   · 链接 / 图片 —— 出行场景用不上，反而容易点到奇怪的地方
 *   · 引用块、嵌套列表 —— 表格已经能表达那类信息
 *
 * 输出是一棵普通的节点树，由 BlockRenderer.vue 渲染成 DOM。
 * 不做 innerHTML，所以不需要 sanitize。
 */

/** 行内节点 */
export type InlineNode =
  | { type: 'text'; text: string }
  | { type: 'strong'; text: string }
  | { type: 'code'; text: string }

/** 块级节点 */
export type BlockNode =
  | { type: 'heading'; level: number; text: string }
  | { type: 'paragraph'; text: string }
  | { type: 'list'; ordered: boolean; items: string[] }
  | { type: 'table'; header: string[]; rows: string[][] }
  | { type: 'code'; text: string }
  | { type: 'divider' }

/**
 * 解析行内格式。
 *
 * 顺序有讲究：先切代码，再处理加粗。
 * 否则 `**a \`b\` c**` 里的反引号会被当成加粗的一部分，结果是错的。
 */
export function parseInline(text: string): InlineNode[] {
  const nodes: InlineNode[] = []
  // 代码用 \u0000 占位，避免它的内容被后面的加粗规则碰到
  const codeSlots: string[] = []

  const withoutCode = text.replace(/`([^`]+)`/g, (_match, inner: string) => {
    codeSlots.push(inner)
    return `\u0000${codeSlots.length - 1}\u0000`
  })

  // 加粗：**xxx** 和 __xxx__
  const parts = withoutCode.split(/(\*\*[^*]+\*\*|__[^_]+__)/g)

  for (const part of parts) {
    if (!part) continue

    const bold = /^\*\*([^*]+)\*\*$/.exec(part) ?? /^__([^_]+)__$/.exec(part)

    if (bold) {
      pushText(nodes, 'strong', restoreCode(bold[1]!, codeSlots))
    } else {
      pushText(nodes, 'text', restoreCode(part, codeSlots))
    }
  }

  return nodes
}

/**
 * 还原代码占位符，同时产出 code 节点。
 *
 * 为什么在这一步才处理代码：
 *   加粗里也可能包着代码（`**用 \`x\` 代替**`），
 *   所以得等加粗定下来，才知道一个代码片段外层是 strong 还是 text。
 */
function restoreCode(text: string, slots: string[]): string {
  return text.replace(/\u0000(\d+)\u0000/g, (_m, i: string) => {
    // 用一个不可能出现在正文里的字符包围，留给 pushText 识别
    return `\u0001${slots[Number(i)] ?? ''}\u0001`
  })
}

/** 把带代码标记的文本拆成 text / strong / code 节点 */
function pushText(nodes: InlineNode[], type: 'text' | 'strong', text: string) {
  if (!text) return

  const pieces = text.split(/\u0001([^\u0001]*)\u0001/g)

  pieces.forEach((piece, index) => {
    if (piece === '') return
    // split 带捕获组时，偶数下标是普通文字，奇数下标是代码内容
    if (index % 2 === 1) {
      nodes.push({ type: 'code', text: piece })
    } else {
      nodes.push({ type, text: piece })
    }
  })
}

/** 表格的分隔行：| --- | :--: | ---: | */
const TABLE_DIVIDER_RE = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/

/** 把 `| a | b |` 切成 ['a', 'b'] */
function splitRow(line: string): string[] {
  let s = line.trim()
  if (s.startsWith('|')) s = s.slice(1)
  if (s.endsWith('|')) s = s.slice(0, -1)

  // `\|` 是转义的竖线，不能当分隔符。
  // 先用占位符替换掉，切完再还原——否则「x\|y」会被切成两格。
  const ESCAPED_PIPE = '\u0002'
  s = s.replace(/\\\|/g, ESCAPED_PIPE)

  return s.split('|').map((cell) => cell.trim().split(ESCAPED_PIPE).join('|'))
}

function looksLikeTable(lines: string[], i: number): boolean {
  // 表格至少两行，且第二行是分隔行
  if (i + 1 >= lines.length) return false
  if (!lines[i]!.includes('|')) return false
  return TABLE_DIVIDER_RE.test(lines[i + 1]!)
}

/** 无序列表项：- / * / • */
const UL_RE = /^\s*[-*•]\s+(.*)$/
/** 有序列表项：1. / 2) */
const OL_RE = /^\s*\d+[.)]\s+(.*)$/
/** 标题：# / ## / ### */
const HEADING_RE = /^\s*(#{1,4})\s+(.*)$/
/** 分隔线：--- / *** */
const DIVIDER_RE = /^\s*([-*_])\1{2,}\s*$/

/**
 * 主入口：把一段 Markdown 解析成块级节点树。
 */
export function parseMarkdown(source: string): BlockNode[] {
  const lines = (source || '').replace(/\r\n/g, '\n').split('\n')
  const blocks: BlockNode[] = []

  let i = 0
  while (i < lines.length) {
    const line = lines[i]!

    // 空行：跳过
    if (!line.trim()) {
      i += 1
      continue
    }

    // 代码块：``` 开头到 ``` 结束
    if (/^\s*```/.test(line)) {
      const body: string[] = []
      i += 1
      while (i < lines.length && !/^\s*```/.test(lines[i]!)) {
        body.push(lines[i]!)
        i += 1
      }
      i += 1 // 跳过结束的 ```
      blocks.push({ type: 'code', text: body.join('\n') })
      continue
    }

    // 表格
    if (looksLikeTable(lines, i)) {
      const header = splitRow(line)
      i += 2 // 跳过表头 + 分隔行

      const rows: string[][] = []
      while (i < lines.length && lines[i]!.includes('|') && lines[i]!.trim()) {
        const cells = splitRow(lines[i]!)
        // 补齐到表头列数：流式输出时最后一行可能只写了一半，
        // 少写的格子留空，别让渲染时读到 undefined
        while (cells.length < header.length) cells.push('')
        rows.push(cells)
        i += 1
      }

      blocks.push({ type: 'table', header, rows })
      continue
    }

    // 标题
    const heading = HEADING_RE.exec(line)
    if (heading) {
      blocks.push({
        type: 'heading',
        level: heading[1]!.length,
        text: heading[2]!.trim(),
      })
      i += 1
      continue
    }

    // 分隔线
    if (DIVIDER_RE.test(line)) {
      blocks.push({ type: 'divider' })
      i += 1
      continue
    }

    // 列表：连续几行同样类型
    const isUl = UL_RE.test(line)
    const isOl = OL_RE.test(line)
    if (isUl || isOl) {
      const items: string[] = []
      const re = isUl ? UL_RE : OL_RE

      while (i < lines.length) {
        const m = re.exec(lines[i]!)
        if (!m) break
        items.push(m[1]!.trim())
        i += 1
      }

      blocks.push({ type: 'list', ordered: isOl, items })
      continue
    }

    // 段落：一直读到空行或另一个块的开头
    const para: string[] = []
    while (i < lines.length) {
      const cur = lines[i]!
      if (!cur.trim()) break
      // 遇到别的块开头就停，交给外层处理
      if (
        HEADING_RE.test(cur) ||
        DIVIDER_RE.test(cur) ||
        UL_RE.test(cur) ||
        OL_RE.test(cur) ||
        /^\s*```/.test(cur) ||
        looksLikeTable(lines, i)
      ) {
        break
      }
      para.push(cur.trim())
      i += 1
    }

    if (para.length) blocks.push({ type: 'paragraph', text: para.join('\n') })
  }

  return blocks
}

/**
 * 判断这段文字里有没有值得渲染的结构。
 *
 * 没有的话直接按纯文本渲染（保留换行），比走解析快，也不会
 * 因为模型偶然打了个 `-` 就把正常句子拆成列表。
 */
export function hasRichSyntax(text: string): boolean {
  if (!text) return false
  return /\||^\s*[-*•]\s|^\s*\d+[.)]\s|^\s*#{1,4}\s|\*\*|`/m.test(text)
}

/**
 * 清掉模型留下的表格残渣。
 *
 * 什么算残渣：
 *   模型想排表格，写了两句又改了主意，末尾留下一个孤零零的 `|`
 *   （截图里就出现过「五点就天黑。|」）。
 *   还有那种只写了一行、凑不成表格的 `| a | b |`。
 *
 * 为什么放在渲染前统一处理：
 *   这类杂质只在「不是表格的地方」出现。真正的表格行会被
 *   parseMarkdown 认出来，不会走到这里。
 *
 * 只处理两种明确的形态，不做通用清洗——
 * 万一用户正文里真的在讨论 `a | b`（比如讲代码），不该被误伤：
 *   1. 段落末尾孤立的 `|`（前面是中文标点或句末）
 *   2. 整行只有 `|` 和空格
 */
export function cleanTableArtifacts(text: string): string {
  if (!text || !text.includes('|')) return text

  return (
    text
      // 行尾的孤立竖线：`。|` `」|` `字|` 这种，前面紧跟句子结尾
      .replace(/([。！？；」』）)\n])\s*\|\s*$/gm, '$1')
      // 整行只有一个/几个竖线
      .replace(/^\s*\|[\s|]*$/gm, '')
  )
}
