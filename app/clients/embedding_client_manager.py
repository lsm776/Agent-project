"""
Embedding 客户端管理器

负责按配置初始化 Embedding 服务客户端，并为字段、指标和用户问题的向量化
提供统一访问入口 (已改造为硅基流动云端 API 版)
"""
from langchain_openai import OpenAIEmbeddings
import asyncio
from typing import Optional

# 🔄 核心改动 1：换成 OpenAI 兼容的类
from langchain_openai import OpenAIEmbeddings

from app.conf.app_config import EmbeddingConfig, app_config


class EmbeddingClientManager:
    """管理 Embedding 服务客户端的初始化与复用"""

    def __init__(self, config: EmbeddingConfig):
        # 🔄 核心改动 2：类型注解换成 OpenAIEmbeddings
        self.client: Optional[OpenAIEmbeddings] = None
        self.config = config

    def init(self):
        """显式初始化客户端，使用云端 API"""
        # 🔄 核心改动 3：使用 config 中的 api_key 和 base_url，并指定模型
        self.client = OpenAIEmbeddings(
            model=self.config.model,
            api_key=self.config.api_key,
            base_url=self.config.base_url,
            check_embedding_ctx_length=False,
            tiktoken_enabled=False,
        )


# 模块级单例，供整个项目复用同一套 Embedding 客户端管理器
embedding_client_manager = EmbeddingClientManager(app_config.embedding)


if __name__ == "__main__":
    embedding_client_manager.init()
    client = embedding_client_manager.client

    async def test():
        """执行一次最小化向量化调用，验证硅基流动 API 是否可用"""
        text = "What is deep learning?"
        query_result = await client.aembed_query(text)
        print(f"向量维度: {len(query_result)}")
        print(f"前3位数字: {query_result[:3]}")

    asyncio.run(test())