"""把测评结果写成报告。

报告分三层：
    总览    通过率，一眼看出这次比上次好还是差
    分类    按题目类型看哪一类在掉分
    明细    失败的题逐条列出：期望什么、实际什么、为什么判定失败
"""

# 从题目 id 前缀推出它属于哪一类，报告里按类分组
CATEGORY_LABELS = {
    "greet": "寒暄",
    "answer": "正常回答",
    "negative": "明确排除的能力",
    "outscope": "知识库外",
    "followup": "追问",
    "self": "问客服自身",
}


def category_of(case_id):
    """answer-03 -> 正常回答"""
    prefix = case_id.split("-")[0]

    return CATEGORY_LABELS.get(prefix, prefix)


def print_summary(passed, total):
    """终端里打一行总览。"""
    rate = passed / total * 100 if total else 0
    print()
    print("=" * 60)
    print(f"通过 {passed}/{total}    通过率 {rate:.1f}%")
    print("=" * 60)


def build_report(results, passed, total, previous=None):
    """生成 markdown 报告。

    previous：上一次的通过率（可选），给了就画一行对比。
    """
    rate = passed / total * 100 if total else 0
    lines = []

    lines.append(f"# 客服测评报告")
    lines.append("")
    lines.append(f"生成时间：{_now()}")
    lines.append("")

    # ---------------- 总览
    lines.append("## 总览")
    lines.append("")
    lines.append("| | 数量 |")
    lines.append("|---|---|")
    lines.append(f"| 通过 | {passed} |")
    lines.append(f"| 失败 | {total - passed} |")
    lines.append(f"| **通过率** | **{rate:.1f}%** |")
    lines.append("")

    if previous is not None:
        delta = rate - previous
        arrow = "+" if delta >= 0 else ""
        lines.append(f"上次通过率 {previous:.1f}%，本次 {arrow}{delta:.1f}%")
        lines.append("")

    # ---------------- 分类
    groups = {}
    for item in results:
        groups.setdefault(category_of(item["id"]), []).append(item)

    lines.append("## 分类通过率")
    lines.append("")
    lines.append("| 类型 | 通过 / 总数 | 通过率 |")
    lines.append("|---|---|---|")

    for name, items in groups.items():
        ok = sum(1 for item in items if item["passed"])
        group_rate = ok / len(items) * 100
        lines.append(f"| {name} | {ok} / {len(items)} | {group_rate:.0f}% |")

    lines.append("")

    # ---------------- 失败明细
    failed = [item for item in results if not item["passed"]]

    if not failed:
        lines.append("## 全部通过")
        lines.append("")
        return "\n".join(lines)

    lines.append(f"## 失败明细（{len(failed)} 道）")
    lines.append("")

    for item in failed:
        lines.append(f"### {item['id']}：{item['q']}")
        lines.append("")
        lines.append(f"- **在测什么**：{item['tests']}")
        lines.append(f"- **依据**：{item['source']}")
        lines.append(f"- **实际走的分支**：{item['branch'] or '（没走到终点）'}")

        if item["hits"]:
            hit_text = "、".join(f"{hit['title']}（{hit['score']}）" for hit in item["hits"][:3])
            lines.append(f"- **检索到**：{hit_text}")
        else:
            lines.append("- **检索到**：无")

        lines.append("")
        lines.append("失败原因：")
        for reason in item["failures"]:
            lines.append(f"- {reason}")

        lines.append("")
        lines.append("实际回答：")
        lines.append("")
        lines.append("> " + item["answer"].replace("\n", "\n> "))
        lines.append("")

    return "\n".join(lines)


def _now():
    from datetime import datetime

    return datetime.now().strftime("%Y-%m-%d %H:%M")
