from datetime import datetime, timedelta
import uuid

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from models.users import User, UserToken
from schemas.users import UserRequest, UserUpdateRequest, UserChangePasswordRequest
from utils import security


#根据用户名查询用户
async def get_user_by_username(db: AsyncSession,username: str):
    result = await db.execute(select(User).where(User.username == username))
    return result.scalar_one_or_none()


#创建用户
async def create_user(db: AsyncSession,user_data: UserRequest):
    #先密码加密
    hashed_password = security.get_hash_password(user_data.password)
    #创建用户
    user = User(
        username=user_data.username,
        password=hashed_password,
    )
    #添加用户到数据库
    db.add(user)
    await db.commit()
    #刷新用户
    await db.refresh(user)
    return user


#生成token
async def create_token(db: AsyncSession,user_id: int):
    #生成token + 设置过期时间 + 查询当前数据库中是否存在该token -> 有，更新，无，创建
    token = str(uuid.uuid4())
    #设置过期时间
    expires_at = datetime.now() + timedelta(days=7)
    query = select(UserToken).where(UserToken.user_id == user_id)
    result = await db.execute(query)
    user_token = result.scalar_one_or_none()

    if user_token:
        user_token.token = token
        user_token.expires_at = expires_at
    else:
        user_token = UserToken(
            user_id=user_id,
            token=token,
            expires_at=expires_at,
        )
        db.add(user_token)
        await db.commit()

    return token


async def authenticate_user(db: AsyncSession,username: str,password: str):
    user = await get_user_by_username(db,username)
    if not user:
        return None
    if not security.verify_password(password,user.password):
        return None

    return user


async def get_user_by_token(db: AsyncSession,token: str):
    result = await db.execute(select(UserToken).where(UserToken.token == token))
    user_token = result.scalar_one_or_none()
    if not user_token or user_token.expires_at < datetime.now():
        return None

    query = select(User).where(User.id == user_token.user_id)
    result = await db.execute(query)
    user = result.scalar_one_or_none()
    return user


async def update_user(db: AsyncSession,username: str,user_data: UserUpdateRequest):
    query = update(User).where(User.username == username).values(**user_data.model_dump(
        exclude_unset=True,
        exclude_none=True
    ))
    result = await db.execute(query)
    await db.commit()

    if result.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    update_user = await get_user_by_username(db,username)
    return update_user


async def change_password(db: AsyncSession,user: User,old_password: str,new_password: str):
    if not security.verify_password(old_password,user.password):
        return False

    hashed_new_pwd = security.get_hash_password(new_password)
    user.password = hashed_new_pwd
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return True
