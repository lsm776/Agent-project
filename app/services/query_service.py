"""
问数查询服务

负责把 API 层传入的自然语言问题转换成一次 LangGraph 工作流执行：
创建初始 State、组装 Runtime Context、消费 graph.astream 的流式输出，
并统一包装成 SSE 文本返回给路由层。

精确缓存：相同问题（规范化后一致）在 TTL 内直接返回上次的 SQL+结果，
不走图、不调 LLM；只缓存成功结果，error 不缓存。
"""

import json

from langchain_openai import OpenAIEmbeddings
from app.agent.context import DataAgentContext
from app.agent.graph import graph
from app.agent.state import DataAgentState
from app.conf.app_config import app_config
from app.core.log import logger
from app.repositories.mysql.dw.dw_mysql_repository import DWMySQLRepository
from app.repositories.mysql.meta.meta_mysql_repository import MetaMySQLRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository
from app.services.query_cache import QueryCache

# QueryService 由依赖层按请求创建，缓存必须放模块级才能跨请求共享
_cache_config = getattr(app_config, "cache", None)
_query_cache = QueryCache(
    ttl_seconds=getattr(_cache_config, "ttl_seconds", 600),
    max_entries=getattr(_cache_config, "max_entries", 256),
)
_cache_enabled = getattr(_cache_config, "enable", True)


def _sse(chunk: dict) -> str:
    # SSE 要求每条消息以 data: 开头，并以两个换行符结束
    # ensure_ascii=False 保留中文进度文案，default=str 兜底处理日期等非 JSON 类型
    return f"data: {json.dumps(chunk, ensure_ascii=False, default=str)}\n\n"


class QueryService:
    """封装一次问数查询所需的业务编排逻辑"""

    def __init__(
        self,
        meta_mysql_repository: MetaMySQLRepository,
        embedding_client: OpenAIEmbeddings,
        dw_mysql_repository: DWMySQLRepository,
        column_qdrant_repository: ColumnQdrantRepository,
        metric_qdrant_repository: MetricQdrantRepository,
    ):
        # MySQL 仓储分别负责元数据补全和真实数仓环境信息读取
        self.meta_mysql_repository = meta_mysql_repository
        self.dw_mysql_repository = dw_mysql_repository

        # 召回链路依赖的向量检索、Embedding 能力由依赖层注入
        self.embedding_client = embedding_client
        self.column_qdrant_repository = column_qdrant_repository
        self.metric_qdrant_repository = metric_qdrant_repository

    async def query(self, query: str):
        """执行一次问数工作流，并逐段产出 SSE 消息"""

        # 精确缓存命中：直接返回上次的 SQL+结果，标注 cache_hit
        if _cache_enabled:
            cached = _query_cache.get(query)
            if cached is not None:
                logger.info(f"精确缓存命中: {query}")
                yield _sse(
                    {
                        "type": "result",
                        "data": cached.data,
                        "sql": cached.sql,
                        "cache_hit": "exact",
                    }
                )
                return

        # State 只放会被图节点读写和合并的业务数据，外部工具对象不塞进 State
        # 三路召回各写不同键；retrieved_value_infos/correction_count 给初始值，
        # merge 节点对前者是必填读取，graph 条件边读后者
        state = DataAgentState(
            query=query,
            keywords=[],
            retrieved_column_infos=[],
            retrieved_metric_infos=[],
            retrieved_value_infos=[],
            table_infos=[],
            metric_infos=[],
            sql="",
            error=None,
            correction_count=0,
        )

        # Context 保存本次图执行需要复用的外部依赖，节点通过 runtime.context 读取
        context = DataAgentContext(
            column_qdrant_repository=self.column_qdrant_repository,
            embedding_client=self.embedding_client,
            metric_qdrant_repository=self.metric_qdrant_repository,
            meta_mysql_repository=self.meta_mysql_repository,
            dw_mysql_repository=self.dw_mysql_repository,
        )

        result_chunk = None
        try:
            # stream_mode="custom" 对应节点内部 writer(...) 写出的进度消息
            async for chunk in graph.astream(
                input=state, context=context, stream_mode="custom"
            ):
                if isinstance(chunk, dict) and chunk.get("type") == "result":
                    result_chunk = chunk
                yield _sse(chunk)
        except Exception as e:
            # 流式接口已经开始返回后不能再改 HTTP 状态码，因此把异常也包装成一条 SSE 消息
            yield _sse({"type": "error", "message": str(e)})
            return

        # 只缓存成功结果；校验失败走 END 时没有 result_chunk，不缓存
        if _cache_enabled and result_chunk is not None:
            _query_cache.put(query, result_chunk.get("sql"), result_chunk.get("data"))
