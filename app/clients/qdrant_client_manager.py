import asyncio
import random
from typing import Optional
from qdrant_client import AsyncQdrantClient, models
from app.conf.app_config import QdrantConfig, app_config


class QdrantClientManager:
    def __init__(self, qdrant_config: QdrantConfig):
        self.qdrant_config = qdrant_config
        self.client: Optional[AsyncQdrantClient] = None

    def _get_url(self):
        return f"http://{self.qdrant_config.host}:{self.qdrant_config.port}"

    def init(self):
        self.client = AsyncQdrantClient(url=self._get_url())

    async def close(self):
        await self.client.close()


qdrant_client_manager = QdrantClientManager(app_config.qdrant)


# ================= 把测试逻辑提出来，改名为 run_demo =================
async def run_demo():
    # 取出真正的 Qdrant 异步客户端
    client = qdrant_client_manager.client

    # 如果集合不存在，就先创建一个集合
    if not await client.collection_exists("my_collection"):
        await client.create_collection(
            collection_name="my_collection",
            vectors_config=models.VectorParams(
                size=10,
                distance=models.Distance.COSINE,
            ),
        )

    # 向集合中写入 100 个随机 point
    await client.upsert(
        collection_name="my_collection",
        points=[
            models.PointStruct(
                id=i,
                vector=[random.random() for _ in range(10)],
            )
            for i in range(100)
        ],
    )

    # 查询
    res = await client.query_points(
        collection_name="my_collection",
        query=[random.random() for _ in range(10)],  # type: ignore
        limit=10,
        score_threshold=0.8,
    )
    print(res)


# ================= 主入口 =================
if __name__ == "__main__":
    # 1. 先初始化客户端
    qdrant_client_manager.init()

    # 2. 运行异步函数
    asyncio.run(run_demo())
