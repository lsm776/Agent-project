"""
SQL 校验节点

负责在真正执行查询前，用数据库解析一次生成的 SQ
校验结果不在这里决定流程走向，而是通过 state["error"] 交给 graph.py 的条件边判断
"""

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.sql_guard import guard_sql
from app.agent.state import DataAgentState
from app.core.log import logger
from app.repositories.mysql.dw.dw_mysql_repository import DWMySQLRepository


async def validate_sql(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """校验 SQL，并返回 error 字段控制后续条件分支"""

    writer = runtime.stream_writer
    step = "校验SQL"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        # 读取 generate_sql 或 correct_sql 写入状态的候选 SQL
        sql = state["sql"]

        # SQL 可用性必须交给真实数仓判断，这里从运行时上下文取 DW Repository
        dw_mysql_repository: DWMySQLRepository = runtime.context["dw_mysql_repository"]

        try:
            # 先过 AST 安全校验（只放行单条 SELECT、封顶 LIMIT），
            # 再用 explain 让数据库判断表名/字段名等是否真实存在
            safe_sql = guard_sql(sql)
            await dw_mysql_repository.validate(safe_sql)
            writer({"type": "progress", "step": step, "status": "success"})
            logger.info("SQL语法正确")
            # 把补了 LIMIT 的安全 SQL 写回状态，后续执行的就是这一条
            return {"sql": safe_sql, "error": None}
        except Exception as e:
            # 不抛出异常中断图执行，而是把错误写入状态，供条件分支进入 correct_sql
            logger.info(f"SQL校验未通过：{str(e)}")
            writer({"type": "progress", "step": step, "status": "success"})
            if state.get("correction_count", 0) >= 2:
                # 修正次数已用完，graph 将直接结束；把原因推给前端，避免无声失败
                writer(
                    {
                        "type": "error",
                        "message": f"SQL 多次修正后仍未通过校验：{e}",
                    }
                )
            return {"error": str(e)}

    except Exception as e:
        logger.error(f"{step} failed: {e}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
