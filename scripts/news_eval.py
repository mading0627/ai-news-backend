"""新闻问答召回评测：15 条口语化问题 → 期望命中的新闻 ID。"""

import sys

sys.path.insert(0, ".")

from ai import rag

CASES = [
    ("国家主席的新年贺词讲了什么", 1),
    ("今年两会什么时候开", 2),
    ("刚发射的通信技术试验卫星是几号", 3),
    ("去年GDP增长了多少", 4),
    ("央行这次降准了多少个点", 5),
    ("国产大飞机C919去哪些国家演示飞行", 6),
    ("春节假期全国出游多少人", 7),
    ("量子计算方面有什么新突破", 8),
    ("万米深地科探井在哪开钻", 14),
    ("今年的中央一号文件发布了吗", 23),
    ("我国发明专利有效量突破多少了", 18),
    ("冬青奥会中国代表团成绩怎么样", 27),
    ("消费促进年活动什么时候启动", 29),
    ("博鳌亚洲论坛2024年年会情况", 45),
    ("去年医保基金运行情况如何", 13),
]


def run(tag: str) -> None:
    hit1 = hit3 = 0
    misses = []
    for question, want in CASES:
        hits = rag.search(question, top_k=3, kinds=("news",))
        ids = [int(h["docId"]) for h in hits]
        if ids and ids[0] == want:
            hit1 += 1
        if want in ids:
            hit3 += 1
        else:
            misses.append((question, want, ids[:2], [h["title"][:20] for h in hits[:2]]))
    n = len(CASES)
    print(f"{tag}: top1={hit1}/{n} ({hit1 / n:.0%})  top3={hit3}/{n} ({hit3 / n:.0%})")
    for m in misses:
        print("  MISS", m[0], "want", m[1], "got", m[2], m[3])


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "current")
