import os

from sqlalchemy.ext.asyncio import create_async_engine,AsyncSession
from sqlalchemy.orm import sessionmaker

from app.core.config import load_environment

load_environment()

DB_URI = os.getenv("DB_URI")
if not DB_URI:
    raise RuntimeError("DB_URI 未设置，请检查 .env 或系统环境变量")

engine = create_async_engine(
    DB_URI,
    echo = True,
    pool_size = 10,
    max_overflow = 20,
    #获得连接超时时间（默认30s）
    pool_timeout = 10,
    #连接回收时间（默认-1永不回收）
    pool_recycle = 3600,
    #连接前是否预检查
    pool_pre_ping = True,
)

AsyncSessionFactory = sessionmaker(
    bind = engine,
    class_=AsyncSession,
    autoflush=True,
    expire_on_commit=False
)
