from sqlalchemy import select, delete, func
from sqlalchemy.ext.asyncio import AsyncSession

from models.favorite import Favorite
from models.news import News


async def is_news_favorite(
        db: AsyncSession,
        news_id: int,
        user_id: int,
):
    query = select(Favorite).where(Favorite.user_id == user_id,Favorite.news_id == news_id)
    result = await db.execute(query)
    return result.first() is not None


async def add_news_favorite(
        db: AsyncSession,
        news_id: int,
        user_id: int,
):
    favorite = Favorite(
        user_id=user_id,
        news_id=news_id,
    )
    db.add(favorite)
    await db.commit()
    await db.refresh(favorite)
    return favorite

async def remove_news_favorite(
        db: AsyncSession,
        news_id: int,
        user_id: int,
):
    query = delete(Favorite).where(Favorite.user_id == user_id,Favorite.news_id == news_id)
    result = await db.execute(query)
    await db.commit()
    return result.rowcount > 0


async def get_favorite_list(
        db: AsyncSession,
        user_id: int,
        page: int = 1,
        page_size: int = 10,
):
    #总量 + 收藏的新闻列表
    count_query = select(func.count(Favorite.id)).where(Favorite.user_id == user_id)
    count_result = await db.execute(count_query)
    total = count_result.scalar_one()

    #获取收藏的新闻列表 + 连表查询 + 收藏时间排序 + 分页
    offset = (page - 1) * page_size

    query = (select(News,Favorite.created_at.label("favorite_time"),Favorite.id.label("favorite_id"))
              .join(Favorite,News.id == Favorite.news_id)
              .where(Favorite.user_id == user_id)
              .order_by(Favorite.created_at.desc())
              .offset(offset)
              .limit(page_size))

    result = await db.execute(query)
    rows = result.all()
    return rows,total


async def remove_all_favorite(
        db: AsyncSession,
        user_id: int,
):
    query = delete(Favorite).where(Favorite.user_id == user_id)
    result = await db.execute(query)
    await db.commit()
    #返回一个删除的数量
    return result.rowcount or 0
