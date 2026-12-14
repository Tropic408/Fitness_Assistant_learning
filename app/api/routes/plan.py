import asyncio
import hashlib
import json
import random
import uuid

from fastapi import APIRouter,Depends

from app.services.agent import generate_plan
from app.integrations.redis import redis_client
from app.schemas.plan import PlanIn,PlanOut
from app.core.security import get_current_user_id

router = APIRouter(prefix="/plan")

#释放锁lua脚本
lock_lua = redis_client.register_script("""
if redis.call("get",KEYS[1])==ARGV[1] then
    return redis.call("del",KEYS[1])
else
    return 0
end
""")


async def release_lock(lock_key, lock_uuid):
    return await lock_lua(keys=[lock_key], args=[lock_uuid])

@router.post("",response_model=PlanOut)
async def take_plan(
        data: PlanIn,
        user_id: int = Depends(get_current_user_id),
):
    #1.拼key
    key = f"plan:{data.gender}:{data.height}:{data.weight}:{data.age}:" \
          f"{hashlib.md5(data.demand.encode()).hexdigest()}"
    #2.查缓存
    cached = await redis_client.get(key)
    if cached is not None:
        return PlanOut(plans=json.loads(cached))
    #3.未命中，尝试拿锁
    lock_uuid = str(uuid.uuid4())
    ok = await redis_client.set(f"lock:{key}",lock_uuid,nx=True,ex=180)
    if ok is not  None:
        cached = await redis_client.get(key)
        if cached is not None:
            return PlanOut(plans=json.loads(cached))
        #调模型
        else:
            plan_result = await generate_plan(data)
        #5.存缓存，value是plan-json
        await redis_client.setex(key,86400 + random.randint(0,3600),json.dumps([p.model_dump() for p in plan_result.plans]))
        #6.释放锁
        await release_lock(f"lock:{key}",lock_uuid)
        return PlanOut(plans=plan_result.plans)
    #没抢到
    for i in range(4):
        await asyncio.sleep(1)
        cached = await redis_client.get(key)
        if cached is not None:
            return PlanOut(plans=json.loads(cached))
        ok = await redis_client.set(f"lock:{key}",lock_uuid,nx=True,ex=180)
        if ok is not None:
            cached = await redis_client.get(key)
            if cached is not None:
                return PlanOut(plans=json.loads(cached))
            # 调模型
            else:
                plan_result = await generate_plan(data)
            # 5.存缓存，value是plan-json
            await redis_client.setex(key, 86400 + random.randint(0,3600), json.dumps([p.model_dump() for p in plan_result.plans]))
            # 6.释放锁
            await release_lock(f"lock:{key}", lock_uuid)
            return PlanOut(plans=plan_result.plans)
    else:
        plan_result = await generate_plan(data)
        await redis_client.setex(key, 86400 + random.randint(0,3600), json.dumps([p.model_dump() for p in plan_result.plans]))
        return PlanOut(plans=plan_result.plans)

