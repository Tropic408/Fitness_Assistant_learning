import os

import redis.asyncio as aioredis

from app.core.config import load_environment

load_environment()

redis_client=aioredis.Redis(host=os.getenv("REDIS_HOST"),
               port=int(os.getenv("REDIS_PORT")),
               db=int(os.getenv("REDIS_DB")),
               password=os.getenv("REDIS_PASSWORD"),
               decode_responses=True
               )

