from qdrant_client import QdrantClient,models
client=QdrantClient(url="http://localhost:6333")
client.create_collection(collection_name="test",vectors_config=models.VectorParams(size=4,distance=models.Distance.COSINE))
client.update_collection(collection_name="test",points=[
        models.PointStruct(
            id=1, # 唯一编号
            vector=[0.1, 0.5, 0.9], # 这 1024 个数字是调用云端 API 算出来的
            payload={"name": "order_amount", "description": "订单金额"} # 附带的小抄
        )
    ])
