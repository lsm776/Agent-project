"""
字段取值召回节点 (MySQL 平替版)

去掉了 Elasticsearch，改用 MySQL 的 LIKE 查询来寻找真实取值。
"""

from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime
from sqlalchemy import text

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.agent.llm import llm
from app.core.log import logger
from app.entities.value_info import ValueInfo
from app.prompt.prompt_loader import load_prompt


async def recall_value(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """从 MySQL 中模糊查询真实取值 (替代 ES)"""

    writer = runtime.stream_writer
    step = "召回字段取值"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        query = state["query"]
        keywords = state["keywords"]

        # 🔪 这里不用 ES 了，我们用数仓的 Session
        dw_mysql_repository = runtime.context["dw_mysql_repository"]
        dw_session = dw_mysql_repository.session

        # 1. 用 LLM 扩展关键词（这部分保留）
        prompt = PromptTemplate(
            template=load_prompt("extend_keywords_for_value_recall"),
            input_variables=["query"],
        )
        chain = prompt | llm | JsonOutputParser()
        result = await chain.ainvoke({"query": query})
        keywords = set(keywords + result)

        # 2. 用 MySQL 模糊查询真实值
        value_infos_map: dict[str, ValueInfo] = {}

        # 假设我们在配置里知道要搜哪些字段的真实值（比如 region_name, product_category）
        # 这里为了演示，我们直接把关键词当成真实值去反查（实际项目中可能需要去元数据里找“哪些字段需要查取值”）
        for keyword in keywords:
            # 暴力的 LIKE 查询，去 dim_region 表里找有没有包含“华北”的词
            sql = f"SELECT DISTINCT region_name FROM dim_region WHERE region_name LIKE '%{keyword}%'"
            res = await dw_session.execute(text(sql))

            for row in res.fetchall():
                real_value = row[0]
                # 包装成 ValueInfo
                val_id = f"dim_region.region_name.{real_value}"
                if val_id not in value_infos_map:
                    value_infos_map[val_id] = ValueInfo(
                        id=val_id, value=real_value, column_id="dim_region.region_name"
                    )

        retrieved_value_infos = list(value_infos_map.values())
        logger.info(
            f"从 MySQL 检索到真实取值：{[v.value for v in retrieved_value_infos]}"
        )

        writer({"type": "progress", "step": step, "status": "success"})
        return {"retrieved_value_infos": retrieved_value_infos}

    except Exception as e:
        logger.error(f"{step} failed: {e}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
