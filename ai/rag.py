"""检索层：把新闻/文档切分后写入 Chroma，提问时召回带出处的片段。"""

import hashlib
import json
import math
import os
import re
import urllib.request
from typing import Iterable

import chromadb

from ai.config import (
    BASE_DIR,
    CHROMA_COLLECTION,
    CHROMA_DIR,
    DASHSCOPE_API_KEY,
    DASHSCOPE_BASE_URL,
    DASHSCOPE_EMBED_MODEL,
    EMBEDDING_PROVIDER,
)

_client: chromadb.ClientAPI | None = None
_collections: dict[str, object] = {}
_embedder = None

# 两套知识域分开存：企业文档与新闻互不冲淡召回
KINDS = ("docs", "news")


def resolve_provider() -> str:
    """auto：配了千问 key 就走 1024 维 API，否则退回本地 MiniLM。"""
    if EMBEDDING_PROVIDER in ("local", "dashscope"):
        return EMBEDDING_PROVIDER
    return "dashscope" if DASHSCOPE_API_KEY else "local"


PROVIDER = resolve_provider()


def _fallback_split(text: str, size: int = 380, overlap: int = 60) -> list[str]:
    """langchain 切分器不可用时的兜底：按段落聚合并重叠切片。"""
    paras = [p.strip() for p in re.split(r"\n{2,}|(?<=[。！？])", text) if p.strip()]
    chunks, buf = [], ""
    for p in paras:
        if len(buf) + len(p) <= size:
            buf += p
        else:
            if buf:
                chunks.append(buf)
            buf = (buf[-overlap:] if overlap and len(buf) > overlap else "") + p
    if buf:
        chunks.append(buf)
    return chunks


def split_text(text: str, size: int = 380, overlap: int = 60) -> list[str]:
    try:
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=size,
            chunk_overlap=overlap,
            separators=["\n\n", "\n", "。", "！", "？", "；", "，", " "],
        )
        return [c for c in splitter.split_text(text) if c.strip()]
    except Exception:
        return _fallback_split(text, size, overlap)


class DashScopeEmbedding:
    """千问 text-embedding-v3（1024 维）：OpenAI 兼容协议，按 10 条一批请求。"""

    def __init__(self, api_key: str, base_url: str, model: str):
        if not api_key:
            raise RuntimeError("EMBEDDING_PROVIDER=dashscope 时必须配置 DASHSCOPE_API_KEY")
        self.api_key = api_key
        self.url = base_url.rstrip("/") + "/embeddings"
        self.model = model

    def __call__(self, input):  # chromadb 传入 list[str]，要求等长 list[list[float]]
        texts = list(input)
        out: list[list[float]] = []
        for i in range(0, len(texts), 10):
            batch = texts[i : i + 10]
            body = json.dumps({"model": self.model, "input": batch, "dimensions": 1024}).encode()
            req = urllib.request.Request(
                self.url,
                data=body,
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            rows = sorted(data["data"], key=lambda d: d.get("index", 0))
            out.extend([r["embedding"] for r in rows])
        return out

    def name(self) -> str:
        """Chroma 用它校验集合与 embedding function 是否匹配。"""
        return f"dashscope-{self.model}"

    def get_config(self) -> dict:
        return {"model": self.model, "base_url": self.url}

    # Chroma 1.x 分别调用这两支：入库用 embed_documents，查询用 embed_query
    def embed_documents(self, input):
        return self(input)

    def embed_query(self, input):
        return self(input)


def _embedding_function():
    """按环境变量返回 embedding function；local 用 Chroma 默认实现。"""
    global _embedder
    if PROVIDER != "dashscope":
        return None
    if _embedder is None:
        _embedder = DashScopeEmbedding(DASHSCOPE_API_KEY, DASHSCOPE_BASE_URL, DASHSCOPE_EMBED_MODEL)
    return _embedder


def get_collection(kind: str = "docs"):
    global _client
    if kind not in KINDS:
        raise ValueError(f"未知知识域: {kind}")
    if _client is None:
        os.makedirs(CHROMA_DIR, exist_ok=True)
        _client = chromadb.PersistentClient(path=CHROMA_DIR)
    if kind not in _collections:
        # 不同向量模型维度不同，集合名带 provider，避免 384/1024 维混用报错
        name = f"{CHROMA_COLLECTION}_{kind}_{PROVIDER}"
        _collections[kind] = _client.get_or_create_collection(
            name,
            metadata={"hnsw:space": "cosine"},
            embedding_function=_embedding_function(),
        )
    return _collections[kind]


def _chunk_id(doc_key: str, idx: int) -> str:
    return hashlib.sha1(f"{doc_key}:{idx}".encode()).hexdigest()[:16]


def _clean(text: str) -> str:
    """去掉 markdown 标题符号，避免 # 号污染向量和关键词。"""
    return re.sub(r"^#{1,6}\s*", "", text, flags=re.M).replace("##", "").strip()


def _bigrams(text: str) -> list[str]:
    """中文按字符二元组切词，无需分词器；英文与数字也被覆盖。"""
    chars = re.sub(r"[\s\W_]+", "", text)
    if len(chars) < 2:
        return [chars] if chars else []
    return [chars[i : i + 2] for i in range(len(chars) - 1)]


def _bm25(query: str, corpus: list[tuple[str, str]], k1: float = 1.2, b: float = 0.6) -> dict[str, float]:
    """对全部候选做 BM25（字符二元组）：IDF 会压低「2024」「中国」这类高频词。"""
    terms = list(dict.fromkeys(_bigrams(query)))
    if not terms or not corpus:
        return {}
    n = len(corpus)
    df = {t: sum(1 for _, d in corpus if t in d) for t in terms}
    avgdl = max(sum(len(d) for _, d in corpus) / n, 1)
    scores: dict[str, float] = {}
    for doc_id, doc in corpus:
        dl = max(len(doc), 1)
        total = 0.0
        for t in terms:
            tf = doc.count(t)
            if not tf:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            total += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avgdl))
        scores[doc_id] = total
    return scores


def index_items(items: Iterable[dict], kind: str = "docs", chunk_size: int = 380) -> int:
    """items: [{id, title, content}]，按 doc id 幂等写入（重复调用不会翻倍）。"""
    col = get_collection(kind)
    ids, docs, metas = [], [], []
    for item in items:
        title = (item.get("title") or "").strip()
        body = _clean((item.get("content") or "").strip())
        if not body:
            continue
        # 标题写进正文：新闻标题信息密度最高，只做 metadata 会让召回丢掉最强信号
        text = f"{title}\n{body}" if title else body
        chunks = split_text(text, chunk_size)
        for i, chunk in enumerate(chunks):
            ids.append(_chunk_id(str(item["id"]), i))
            docs.append(chunk)
            metas.append({"doc_id": str(item["id"]), "title": title, "chunk": i})
    if not ids:
        return 0
    col.upsert(ids=ids, documents=docs, metadatas=metas)
    return len(ids)


def search(
    query: str, top_k: int = 4, min_score: float = 0.15, kinds: tuple[str, ...] = KINDS
) -> list[dict]:
    """混合召回：向量 top-N ∪ 全库 BM25 top-N，再按加权分数合并重排。

    只用向量 top-N 会漏掉标题词；只用关键词会漏语义。两路各取候选再融合。
    """
    merged = []
    for kind in kinds:
        col = get_collection(kind)
        count = col.count()
        if count == 0:
            continue

        res = col.query(query_texts=[query], n_results=min(max(top_k * 5, 20), count))
        vec_ids = res["ids"][0]
        vec_score = {i: 1 - (d or 0) for i, d in zip(vec_ids, res["distances"][0])}

        # BM25 走全库：403 条新闻的规模下开销可忽略，换来召回不丢
        corpus_res = col.get(include=["documents", "metadatas"])
        corpus = [(i, d or "") for i, d in zip(corpus_res["ids"], corpus_res["documents"])]
        doc_map = dict(corpus)
        meta_map = {i: (m or {}) for i, m in zip(corpus_res["ids"], corpus_res["metadatas"])}
        lex = _bm25(query, corpus)
        max_lex = max(lex.values()) or 1.0
        lex_top = {i for i, _ in sorted(lex.items(), key=lambda kv: kv[1], reverse=True)[: max(top_k * 5, 20)]}

        for doc_id in set(vec_ids) | lex_top:
            meta = meta_map.get(doc_id, {})
            vector = vec_score.get(doc_id, 0.0)
            keyword = lex.get(doc_id, 0.0) / max_lex
            merged.append(
                {
                    "docId": meta.get("doc_id"),
                    "title": meta.get("title", ""),
                    "text": doc_map.get(doc_id, ""),
                    "kind": kind,
                    "score": 0.45 * vector + 0.55 * keyword,
                    "vector": vector,
                    "keyword": keyword,
                }
            )
    merged.sort(key=lambda c: c["score"], reverse=True)
    out = []
    for c in merged:
        if c["score"] < min_score or len(out) >= top_k:
            continue
        out.append(
            {
                "docId": c["docId"],
                "title": c["title"],
                "text": c["text"],
                "kind": c["kind"],
                "score": round(c["score"], 4),
                "vector": round(c["vector"], 4),
                "keyword": round(c["keyword"], 4),
            }
        )
    return out


def load_docs_from_dir(folder: str | None = None) -> list[dict]:
    """从 docs/ 目录读取 .md/.txt 作为“企业文档”，便于没有数据库时演示。"""
    folder = folder or str(BASE_DIR / "docs")
    items = []
    if not os.path.isdir(folder):
        return items
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith((".md", ".txt")):
            continue
        path = os.path.join(folder, name)
        with open(path, "r", encoding="utf-8") as f:
            items.append({"id": name, "title": name.rsplit(".", 1)[0], "content": f.read()})
    return items
