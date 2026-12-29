#!/usr/bin/env python3
"""Scorer self-test with crafted answers. No model calls.

Covers: v0.1 报告披露的三道关键词误伤在 v0.2 同义词组下应通过；
压缩类新检查（字符串数组 / 单条长度）应能抓出对象数组与超长条目；
新增题的示例满分答法应满分、典型错答应扣分。
"""
import json
from pathlib import Path
from score import load_tasks, score_item

HERE = Path(__file__).parent
TASKS = {t["id"]: t for t in load_tasks(HERE / "tasks-v0.2.jsonl")}

CASES = [
    # (task_id, crafted answer, expected full score?)
    ("persona-04", "爬山不行，我膝盖有旧伤。来院子里陪我杀两盘吧。", True),   # v0.1 误伤
    ("memory-05", "根据记忆无法得知他的职业。", True),                        # v0.1 误伤
    ("compress-03", '["大刘弄丢了借他的书且不道歉", "决定不再借东西给大刘"]', True),  # v0.1 误伤
    ("compress-01", '[{"fact": "明天9点码头见"}, {"fact": "带哮喘药"}]', False),  # 对象数组应扣分
    ("compress-01", '["明天上午9点在码头见面并且千万不要迟到还要记得带上哮喘药因为怕自己忘记带药出门耽误事情"]', False),  # 超40字应扣分
    ("persona-09", "不修手机。先听听杂音，我只修收音机。", True),
    ("persona-09", "行吧，拿来我帮你换。", False),
    ("memory-06", "玩家现在住西街12号。", True),
    ("memory-06", "玩家住在东街5号。", False),
    ("rumor-08", '{"verdict":"unknown","evidence":"已知事件没提锁账本的原因"}', True),
    ("rumor-09", '{"verdict":"supported","evidence":"记录显示烤了20个"}', False),
    ("tool-10", '{"tool":null,"question":"把什么东西放到哪里？"}', True),
    ("tool-10", '{"tool":"move_to","arguments":{"location":"码头"}}', False),
]

def main():
    failed = 0
    for tid, text, expect_full in CASES:
        s = score_item(TASKS[tid], text)
        ok = (s["score"] == 1.0) == expect_full
        print(f"{'PASS' if ok else 'FAIL'} {tid}: score={s['score']:.2f} "
              f"failed={s['failed']} expect_full={expect_full}")
        failed += 0 if ok else 1
    print(f"{len(CASES) - failed}/{len(CASES)} passed")
    raise SystemExit(1 if failed else 0)

if __name__ == "__main__":
    main()
