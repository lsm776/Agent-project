"""
字段取值召回节点 (MySQL LIKE 版)

不用 Elasticsearch：值召回面向的是维度表的枚举取值（地区、品类、品牌等），
数据量小，MySQL LIKE 足够；量级上来（事实表也要做值检索）再引入 ES。

参与召回的字段由 conf/meta_config.yaml 中 value_recall: true 标记，
表名/字段名来自配置白名单并做标识符校验，关键词走绑定参数防注入。

本节点是增强项而非必需项：失败时降级返回空列表，不中断主链路。
"""

import re
from functools import lru_cache
from pathlib import Path

from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime
from omegaconf import OmegaConf
from sqlalchemy import text

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.agent.llm import llm
from app.conf.meta_config import MetaConfig
from app.core.log import logger
from app.entities.value_info import ValueInfo
from app.prompt.prompt_loader import load_prompt

# 表名/字段名只能是合法标识符；它们来自配置而非用户输入，
# 校验通过后才允许拼进 SQL（标识符没法用绑定参数传）
_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_META_CONFIG_PATH = Path(__file__).parents[3] / "conf" / "meta_config.yaml"


@lru_cache(maxsize=1)
def _value_recall_columns() -> list[tuple[str, str]]:
    """从元数据配置读出参与值召回的 (表名, 字段名) 列表（白名单）。"""
    context = OmegaConf.load(_META_CONFIG_PATH)
    schema = OmegaConf.structured(MetaConfig)
    meta_config: MetaConfig = OmegaConf.to_object(OmegaConf.merge(schema, context))

    columns: list[tuple[str, str]] = []
    for table in meta_config.tables or []:
        for column in table.columns:
            if not getattr(column, "value_recall", False):
                continue
            if not (_IDENTIFIER_RE.match(table.name) and _IDENTIFIER_RE.match(column.name)):
                logger.warning(f"值召回跳过非法标识符: {table.name}.{column.name}")
                continue
            columns.append((table.name, column.name))
    return columns


def _escape_like(keyword: str) -> str:
    """转义 LIKE 通配符，让 %/_ 按字面匹配（配合 ESCAPE '!'）。"""
    return keyword.replace("!", "!!").replace("%", "!%").replace("_", "!_")


async def recall_value(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """按配置的枚举字段，用 MySQL LIKE 模糊查询真实取值"""

    writer = runtime.stream_writer
    step = "召回字段取值"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        query = state["query"]
        keywords = state["keywords"]

        dw_mysql_repository = runtime.context["dw_mysql_repository"]
        dw_session = dw_mysql_repository.session

        # 1. 用 LLM 扩展关键词（如“华北”扩展出可能的地区取值词）
        prompt = PromptTemplate(
            template=load_prompt("extend_keywords_for_value_recall"),
            input_variables=["query"],
        )
        chain = prompt | llm | JsonOutputParser()
        result = await chain.ainvoke({"query": query})
        keywords = {k for k in set(keywords + result) if k and k.strip()}

        # 2. 对配置中每个值召回字段，逐关键词参数化 LIKE 查询
        value_infos_map: dict[str, ValueInfo] = {}
        for table_name, column_name in _value_recall_columns():
            sql = (
                f"SELECT DISTINCT {column_name} FROM {table_name} "
                f"WHERE {column_name} LIKE :keyword ESCAPE '!' LIMIT 20"
            )
            for keyword in keywords:
                res = await dw_session.execute(
                    text(sql), {"keyword": f"%{_escape_like(keyword)}%"}
                )
                for row in res.fetchall():
                    real_value = row[0]
                    if real_value is None:
                        continue
                    column_id = f"{table_name}.{column_name}"
                    val_id = f"{column_id}.{real_value}"
                    if val_id not in value_infos_map:
                        value_infos_map[val_id] = ValueInfo(
                            id=val_id, value=real_value, column_id=column_id
                        )

        retrieved_value_infos = list(value_infos_map.values())
        logger.info(
            f"从 MySQL 检索到真实取值：{[(v.column_id, v.value) for v in retrieved_value_infos]}"
        )

        writer({"type": "progress", "step": step, "status": "success"})
        return {"retrieved_value_infos": retrieved_value_infos}

    except Exception as e:
        # 值召回是增强项：失败降级为空列表，主链路继续用字段/指标召回结果
        logger.warning(f"{step} failed, degrade to empty: {e}")
        writer({"type": "progress", "step": step, "status": "warning"})
        return {"retrieved_value_infos": []}
