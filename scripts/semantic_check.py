"""语义型查询对比：问题与标题几乎没有字面重合，用来区分纯关键词 vs 向量能力。"""

import sys

sys.path.insert(0, ".")

from ai import rag

QUERIES = [
    "央行放水了多少钱",
    "国家最高领导人送了什么新年祝福",
    "老百姓过年出去旅游的人多不多",
    "太空探索又有什么新进展",
    "给种地的农民有什么补贴政策",
]

print("provider =", rag.EMBEDDING_PROVIDER)
for q in QUERIES:
    hits = rag.search(q, top_k=3, kinds=("news",))
    top = hits[0] if hits else {}
    print(f"{q}  ->  {top.get('title', '(无)')}  score={top.get('score')}")
