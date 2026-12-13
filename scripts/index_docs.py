"""把 docs/ 目录和（可选）数据库新闻写入向量库。用法：
    python scripts/index_docs.py docs
    python scripts/index_docs.py news
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ai import rag  # noqa: E402


async def main(source: str):
    if source in ("db", "news"):
        from sqlalchemy import select

        from config.db_conf import AsyncSessionLocal, async_engine
        from models.news import News

        try:
            async with AsyncSessionLocal() as session:
                rows = (await session.execute(select(News).limit(500))).scalars().all()
            items = [{"id": n.id, "title": n.title, "content": n.content} for n in rows]
            chunks = rag.index_items(items, kind="news")
            print(
                f"source=news docs={len(items)} chunks={chunks} "
                f"total={rag.get_collection('news').count()}"
            )
        finally:
            # 不 dispose 的话，解释器退出时 aiomysql 连接会在已关闭的事件循环上回收，刷一堆报错
            await async_engine.dispose()
    else:
        items = rag.load_docs_from_dir()
        chunks = rag.index_items(items, kind="docs")
        print(
            f"source=docs docs={len(items)} chunks={chunks} "
            f"total={rag.get_collection('docs').count()}"
        )


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "docs"))
