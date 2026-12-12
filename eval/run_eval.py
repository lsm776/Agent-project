"""
问数评测脚本：逐条调本地 API 跑 eval/cases.yaml，输出 eval/report.md。

只自动判定「SQL 是否生成 / 是否执行成功 / 耗时」；
结果是否正确（口径、过滤条件、数值）由人工在 report.md 的判定列填写，
脚本不假装自动判对。判定口径见 eval/README.md。

用法（先启动后端 uvicorn main:app）：
    python eval/run_eval.py [--base-url http://localhost:8000]
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

EVAL_DIR = Path(__file__).resolve().parent


def run_case(base_url: str, question: str, timeout: float = 180) -> dict:
    """调 POST /api/query，消费 SSE 流，提取最终 result / error。"""
    request = urllib.request.Request(
        f"{base_url}/api/query",
        data=json.dumps({"query": question}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    started = time.monotonic()
    result, error, cache_hit = None, None, None
    with urllib.request.urlopen(request, timeout=timeout) as response:
        for raw_line in response:
            line = raw_line.decode("utf-8").strip()
            if not line.startswith("data:"):
                continue
            try:
                chunk = json.loads(line[len("data:"):].strip())
            except json.JSONDecodeError:
                continue
            if chunk.get("type") == "result":
                result = chunk
                cache_hit = chunk.get("cache_hit")
            elif chunk.get("type") == "error":
                error = chunk.get("message")
    return {
        "sql": (result or {}).get("sql"),
        "data": (result or {}).get("data"),
        "error": error,
        "cache_hit": cache_hit,
        "elapsed": time.monotonic() - started,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    args = parser.parse_args()

    cases = yaml.safe_load((EVAL_DIR / "cases.yaml").read_text(encoding="utf-8"))["cases"]

    rows = []
    for case in cases:
        print(f"[{case['id']}/{len(cases)}] {case['question']}")
        try:
            outcome = run_case(args.base_url, case["question"])
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"\n连不上 {args.base_url}：{e}")
            print("请先启动后端（uvicorn main:app），并确认 MySQL/Qdrant 已启动、元数据已构建。")
            return 1
        sql = outcome["sql"] or ""
        keyword_hits = [
            kw for kw in case["expected_sql_keywords"] if kw.lower() in sql.lower()
        ]
        rows.append(
            {
                **case,
                **outcome,
                "executed": outcome["data"] is not None and outcome["error"] is None,
                "keyword_coverage": f"{len(keyword_hits)}/{len(case['expected_sql_keywords'])}",
            }
        )

    executed = sum(1 for r in rows if r["executed"])
    lines = [
        "# 问数评测报告",
        "",
        f"- case 总数：{len(rows)}",
        f"- 执行成功：{executed}（执行成功率 {executed / len(rows):.0%}）",
        "- 结果正确率：人工判定后填写（见 eval/README.md 口径）",
        "",
        "| id | 类型 | 问题 | SQL生成 | 执行成功 | 要点覆盖 | 耗时(s) | 缓存 | 人工判定(对/错) | badcase 分类 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['id']} | {r['type']} | {r['question']} | "
            f"{'是' if r['sql'] else '否'} | {'是' if r['executed'] else '否'} | "
            f"{r['keyword_coverage']} | {r['elapsed']:.1f} | {r['cache_hit'] or '-'} |  |  |"
        )
    lines += ["", "## 各 case 生成的 SQL", ""]
    for r in rows:
        lines += [f"### {r['id']}. {r['question']}", ""]
        lines.append(f"期望表：{', '.join(r['expected_tables'])}；期望要点：{', '.join(r['expected_sql_keywords'])}")
        lines += ["", "```sql", r["sql"] or f"（无 SQL，error: {r['error']}）", "```", ""]

    report_path = EVAL_DIR / "report.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n执行成功率 {executed}/{len(rows)} = {executed / len(rows):.0%}，报告已写 {report_path}")
    print("下一步：人工逐条核对结果，在 report.md 填判定列与 badcase 分类。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
