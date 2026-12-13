"""连库自检：从 .env 的 DB_URL 读取连接信息，不写死任何账号密码。"""

import asyncio
import os
import sys

import aiomysql
from dotenv import load_dotenv
from sqlalchemy.engine import make_url

load_dotenv()


async def main():
    url = os.getenv("DB_URL")
    if not url:
        sys.exit("需要 DB_URL 环境变量：复制 .env.example 为 .env 并填写连接串")

    u = make_url(url)
    conn = await aiomysql.connect(
        host=u.host or "127.0.0.1",
        port=u.port or 3306,
        user=u.username or "root",
        password=u.password or "",
        db=u.database or "news_app",
        charset="utf8",
    )
    async with conn.cursor() as cur:
        await cur.execute("SHOW TABLES")
        tables = [r[0] for r in await cur.fetchall()]
        print("tables:", tables)
        for t in ("news", "news_category", "users", "favorite", "history"):
            if t in tables:
                await cur.execute(f"SELECT COUNT(*) FROM `{t}`")
                print(f"  {t}: {(await cur.fetchone())[0]} rows")
        if "news" in tables:
            await cur.execute("SELECT id, title, CHAR_LENGTH(content) FROM news LIMIT 3")
            for row in await cur.fetchall():
                print("  sample:", row)
    conn.close()


asyncio.run(main())
