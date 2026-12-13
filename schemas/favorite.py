from datetime import datetime

from pydantic import BaseModel, Field, ConfigDict

from schemas.base import NewsItemBase


class FavoriteCheckResponse(BaseModel):
    is_favorite: bool = Field(...,alias="isFavorite")


class FavoriteAddRequest(BaseModel):
    news_id: int = Field(...,alias="newsId")


class FavoritenewsItemResponse(NewsItemBase):
    favorite_time: datetime = Field(alias="favoriteTime")
    favorite_id: int = Field(alias="favoriteId")
    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )



class FavoriteListResponse(BaseModel):
    list: list[FavoritenewsItemResponse]
    total: int
    has_more: bool = Field(alias="hasMore")

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )
