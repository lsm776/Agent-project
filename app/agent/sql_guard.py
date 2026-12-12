"""
SQL 安全校验（AST 沙箱）

模型生成的 SQL 在执行前必须先过这里：用 sqlglot 把 SQL 解析成 AST，
只放行单条只读 SELECT，并给结果集封顶。校验不通过抛 ValueError，
由调用方走现有的 error 通道（validate_sql）或直接中断（run_sql）。
"""

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

# 单次查询最多返回的行数：无 LIMIT 时自动补上，超过时封顶
MAX_LIMIT = 1000

# 无论出现在哪个位置都拒绝的写操作 / DDL 节点类型
_FORBIDDEN_NODES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.TruncateTable,
    exp.Into,  # SELECT ... INTO @var / INTO TABLE
)


def guard_sql(sql: str) -> str:
    """校验模型生成的 SQL，返回可安全执行的 SQL；不安全则抛 ValueError。"""
    if not sql or not sql.strip():
        raise ValueError("SQL 为空，拒绝执行")

    try:
        statements = [s for s in sqlglot.parse(sql, read="mysql") if s is not None]
    except ParseError as e:
        raise ValueError(f"SQL 解析失败，拒绝执行：{e}") from e

    if len(statements) != 1:
        raise ValueError(f"只允许单条 SQL，检测到 {len(statements)} 条，拒绝执行")

    tree = statements[0]

    # 根节点必须是 SELECT（WITH ... SELECT 的根节点也是 Select）；
    # INSERT/UPDATE/DELETE/DROP 等在这里就被挡住
    if not isinstance(tree, exp.Select):
        raise ValueError(
            f"只允许 SELECT 查询，检测到 {type(tree).__name__} 语句，拒绝执行"
        )

    # 子查询/CTE 里藏的写操作和 SELECT INTO 同样拒绝
    for node_type in _FORBIDDEN_NODES:
        if tree.find(node_type) is not None:
            raise ValueError(
                f"SQL 中包含不允许的操作 {node_type.__name__}，拒绝执行"
            )

    # SELECT ... FOR UPDATE 会加行锁，问数场景不需要，拒绝
    if tree.args.get("locks"):
        raise ValueError("不允许 SELECT ... FOR UPDATE 加锁查询，拒绝执行")

    _apply_limit(tree)

    return tree.sql(dialect="mysql")


def _apply_limit(tree: exp.Select) -> None:
    """无 LIMIT 补 LIMIT MAX_LIMIT；LIMIT 超过上限则封顶。"""
    limit = tree.args.get("limit")
    if limit is None:
        tree.set("limit", exp.Limit(expression=exp.Literal.number(MAX_LIMIT)))
        return

    expr = limit.args.get("expression")
    # LIMIT 必须是字面量整数；占位符/表达式无法确认上限，直接拒绝
    if not isinstance(expr, exp.Literal) or not expr.name.isdigit():
        raise ValueError("LIMIT 必须是正整数，拒绝执行")
    if int(expr.name) > MAX_LIMIT:
        limit.set("expression", exp.Literal.number(MAX_LIMIT))
