import os

from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

load_dotenv()

# 连接串只从环境变量读取（.env），代码里不写任何库账号密码。
ASYNC_DATABASE_URL = os.getenv("DB_URL")
if not ASYNC_DATABASE_URL:
    raise RuntimeError(
        "缺少 DB_URL 环境变量：请复制 .env.example 为 .env 并填写，"
        "例如 mysql+aiomysql://user:password@localhost:3306/news_app?charset=utf8"
    )

async_engine = create_async_engine(
    ASYNC_DATABASE_URL,
    echo=os.getenv("DB_ECHO", "false").lower() == "true",  # 默认关闭 SQL 日志，调试再开
    pool_size=10,      # 连接池大小
    max_overflow=20,   # 最大溢出连接数
    pool_pre_ping=True,  # 取连接前先探活，避免 MySQL 8 小时超时后拿到死连接
    pool_recycle=1800,   # 半小时回收一次连接
)

AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,          # 绑定异步引擎
    expire_on_commit=False,     # 关闭会话后不再重新查询数据库
    class_=AsyncSession,        # 使用异步会话类
)


async def get_database():
    async with AsyncSessionLocal() as session:
        try:
            yield session           # 返回异步会话
            await session.commit()  # 提交事务
        except Exception as e:
            await session.rollback()  # 发生异常则回滚
            raise e
        finally:
            await session.close()   # 关闭会话
