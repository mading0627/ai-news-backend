"""用当前 EMBEDDING_PROVIDER 重建 news + docs 两套索引。"""

import asyncio
import sys
import time

sys.path.insert(0, ".")

from sqlalchemy import select

from ai import rag
from config.db_conf import AsyncSessionLocal, async_engine
from models.news import News


async def main() -> None:
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(select(News.id, News.title, News.content).limit(500))).all()
    items = [{"id": r[0], "title": r[1], "content": r[2]} for r in rows]
    started = time.time()
    news_chunks = rag.index_items(items, kind="news")
    doc_chunks = rag.index_items(rag.load_docs_from_dir(), kind="docs")
    print(
        "provider=%s news=%d docs=%d %.1fs collection=%s"
        % (
            rag.PROVIDER,
            news_chunks,
            doc_chunks,
            time.time() - started,
            rag.get_collection("news").name,
        )
    )
    print("counts", rag.get_collection("news").count(), rag.get_collection("docs").count())
    await async_engine.dispose()


asyncio.run(main())
