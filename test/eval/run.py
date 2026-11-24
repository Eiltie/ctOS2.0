"""跑测评集，出报告。

用法：
    python -X utf8 -m test.eval.run                     全量跑
    python -X utf8 -m test.eval.run --quick             只跑前几道（改代码后快速看一眼）
    python -X utf8 -m test.eval.run --id answer-01      只跑某一道
    python -X utf8 -m test.eval.run --no-save           不写结果文件

结果写到 test/eval/results/，报告同时打印到终端。
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import yaml

from test.eval.judge import judge
from test.eval.report import build_report, print_summary
from test.eval.runner import run_case

CASES_DIR = Path(__file__).resolve().parent / "cases"
RESULTS_DIR = Path(__file__).resolve().parent / "results"

# --quick 时每个套件只跑前几道
QUICK_LIMIT = 5


def load_cases(suite="customer"):
    """读题目文件，返回题目列表。"""
    path = CASES_DIR / f"{suite}.yaml"

    if not path.exists():
        raise FileNotFoundError(f"没有这个测评集：{path}")

    return yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]


def main():
    parser = argparse.ArgumentParser(description="跑客服测评集")
    parser.add_argument("--suite", default="customer", help="哪个测评集（默认 customer）")
    parser.add_argument("--quick", action="store_true", help=f"每个套件只跑前 {QUICK_LIMIT} 道")
    parser.add_argument("--id", help="只跑指定编号的题")
    parser.add_argument("--no-save", action="store_true", help="不写结果文件")
    args = parser.parse_args()

    cases = load_cases(args.suite)

    if args.id:
        cases = [case for case in cases if case["id"] == args.id]
        if not cases:
            print(f"没有编号为「{args.id}」的题")
            return 1

    if args.quick:
        cases = cases[:QUICK_LIMIT]

    print(f"共 {len(cases)} 道题，开始跑…\n")

    results = []

    for index, case in enumerate(cases, 1):
        print(f"[{index}/{len(cases)}] {case['id']}  {case['q'][:40]}", end="  ", flush=True)

        output = run_case(case["q"], case.get("history") or [])
        passed, failures = judge(case, output)

        print("通过" if passed else f"失败（{len(failures)} 条）")

        results.append({
            "id": case["id"],
            "q": case["q"],
            "source": case.get("source", ""),
            "tests": case.get("tests", ""),
            "passed": passed,
            "failures": failures,
            "branch": output["branch"],
            "answer": output["answer"],
            "hits": [{"title": hit["title"], "score": round(hit["score"], 3)}
                     for hit in output["hits"]],
        })

    passed_count = sum(1 for item in results if item["passed"])
    total = len(results)

    print_summary(passed_count, total)

    report = build_report(results, passed_count, total)

    if not args.no_save:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        json_path = RESULTS_DIR / f"{args.suite}-{stamp}.json"
        md_path = RESULTS_DIR / f"{args.suite}-{stamp}.md"

        json_path.write_text(
            json.dumps({"suite": args.suite, "passed": passed_count,
                        "total": total, "results": results},
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        md_path.write_text(report, encoding="utf-8")

        print(f"\n结果：{json_path}")
        print(f"报告：{md_path}")

    # 有失败就返回非 0，方便以后接 CI
    return 0 if passed_count == total else 1


if __name__ == "__main__":
    sys.exit(main())
