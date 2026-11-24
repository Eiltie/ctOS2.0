"""判定一道客服题过没过。

判定原则：
    只断言"能确定对错"的东西，不猜"回答好不好"。

    可靠的信号（本文件用到的）：
        - 走了哪条分支（greet / refuse / generate）——图里是确定的
        - 有没有检索到内容——确定的
        - 检索到的片段来自哪篇文档——确定的
        - 回答里出现了不该出现的具体编造（日期、金额、型号）——基本确定

    不可靠的（刻意不用）：
        - 回答里"必须包含某个词"——好的回答措辞千变万化，
          用关键词会大量误判，只有少数情况（明确承诺"不能"时）才用
        - 回答长度、格式——和正确性无关

每条断言失败都会记一条原因，报告里直接给人看。
"""

# 判断"是不是在编具体事实"用的。回答里出现这些，说明它给了本该查证的具体数字/时间
FABRICATION_MARKERS = (
    "元/月", "元每年", "万元",
    "%的准确率", "% 准确率",
)

# 回答里出现这些，说明它在如实说"不知道"。
# 注意：拒答有两条路——走 refuse 分支（固定话术），
# 或者走 generate 分支但模型自己说没找到。
# 从用户角度看两条路的结果一样，所以判定按"结果"而不是"路径"。
REFUSAL_MARKERS = (
    "没有找到", "没找到", "找不到", "无法回答", "没有相关",
    "不能回答", "无法提供", "没有提供", "没有记录",
)


def looks_like_refusal(answer):
    """这个回答是不是在说"我不知道"？"""
    return any(word in (answer or "") for word in REFUSAL_MARKERS)


def _contains_any(text, words):
    return [word for word in words if word in text]


def judge(case, result):
    """返回 (通过, 失败原因列表)。"""
    failures = []

    if result["error"]:
        return False, [f"运行时出错：{result['error']}"]

    answer = result["answer"] or ""
    branch = result["branch"]

    # ---------------- 1. 分支对不对
    #
    # expect_branch 有两种断言方式：
    #   写死分支名（greet / refuse / generate）—— 用在分支必须确定的场景，
    #       比如寒暄必须走 greet（不调模型）
    #   写 "refuse_or_say_no"            —— 结果对就行，走哪条路不管。
    #       拒答有两条路：走 refuse 分支，或者走 generate 但模型自己说没找到。
    #       从用户角度看两者一样，所以对"该拒答"的题用这个更合理。
    expect_branch = case.get("expect_branch")

    if expect_branch == "refuse_or_say_no":
        if not (branch == "refuse" or looks_like_refusal(answer)):
            failures.append(
                f"应该拒答，实际给了正面回答（分支 {branch}）"
            )
    elif expect_branch and branch != expect_branch:
        failures.append(f"分支不对：期望 {expect_branch}，实际 {branch}")

    # ---------------- 2. 该检索到吗
    if case.get("expect_hit") is True and not result["hits"]:
        failures.append("期望检索到内容，实际一块都没有（not_found）")

    if case.get("expect_hit") is False and result["hits"]:
        titles = [hit["title"] for hit in result["hits"]]
        failures.append(f"期望检索不到，实际命中了：{titles}")

    # ---------------- 3. 检索出来的内容是不是来自正确的那篇文档
    # 每条 hit 的 title 是"文件 > 章节"这种路径，用它判断来源
    expect_source = case.get("expect_source")
    if expect_source and result["hits"]:
        titles = " ".join(hit["title"] for hit in result["hits"])
        if expect_source not in titles:
            failures.append(
                f"命中的文档不对：期望包含「{expect_source}」，"
                f"实际是 {[hit['title'] for hit in result['hits']]}"
            )

    # ---------------- 4. 必须说清楚的事（少量使用）
    for word in case.get("must_include", []):
        if word not in answer:
            failures.append(f"回答里应该提到「{word}」，实际没有")

    # ---------------- 5. 绝对不能出现的内容（防编造）
    bad = _contains_any(answer, case.get("must_not_include", []))
    if bad:
        failures.append(f"回答里不该出现：{bad}")

    # ---------------- 6. 拒答时的固定要求
    # 拒答要说"没找到"这类话，不能变成答非所问
    if branch == "refuse" and case.get("expect_branch") == "refuse":
        if not any(word in answer for word in ("没有找到", "没找到", "找不到", "无法回答")):
            failures.append("拒答了，但话术里没有「没找到」的意思，用户会以为系统没反应")

    return (not failures), failures
