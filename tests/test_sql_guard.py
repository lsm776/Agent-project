"""sql_guard 单元测试：纯本地运行，不连数据库。"""

import pytest

from app.agent.sql_guard import MAX_LIMIT, guard_sql


def test_normal_select_with_limit_kept():
    sql = guard_sql("SELECT region_name, SUM(amount) AS total FROM fact_order GROUP BY region_name LIMIT 10")
    assert "LIMIT 10" in sql
    assert sql.upper().startswith("SELECT")


def test_missing_limit_is_added():
    sql = guard_sql("SELECT * FROM dim_region WHERE region_name = '华北'")
    assert sql.endswith(f"LIMIT {MAX_LIMIT}")


def test_oversized_limit_is_capped():
    sql = guard_sql("SELECT * FROM fact_order LIMIT 999999")
    assert sql.endswith(f"LIMIT {MAX_LIMIT}")


def test_limit_with_offset_is_capped():
    # MySQL 的 LIMIT offset, count 写法，count 超限也要封顶
    sql = guard_sql("SELECT * FROM fact_order LIMIT 10, 5000")
    assert f"LIMIT {MAX_LIMIT}" in sql
    assert "OFFSET 10" in sql


def test_cte_select_allowed():
    sql = guard_sql("WITH t AS (SELECT 1 AS x) SELECT * FROM t")
    assert sql.upper().startswith("WITH")
    assert sql.endswith(f"LIMIT {MAX_LIMIT}")


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO fact_order VALUES (1)",
        "UPDATE fact_order SET amount = 0",
        "DELETE FROM fact_order",
        "DROP TABLE fact_order",
        "ALTER TABLE fact_order ADD COLUMN x INT",
        "CREATE TABLE t (x INT)",
        "TRUNCATE TABLE fact_order",
    ],
)
def test_write_and_ddl_rejected(sql):
    with pytest.raises(ValueError):
        guard_sql(sql)


def test_multiple_statements_rejected():
    with pytest.raises(ValueError):
        guard_sql("SELECT * FROM dim_region; DROP TABLE dim_region")


def test_select_into_rejected():
    with pytest.raises(ValueError):
        guard_sql("SELECT region_name INTO @x FROM dim_region")
    with pytest.raises(ValueError):
        guard_sql("SELECT * INTO OUTFILE '/tmp/x.csv' FROM dim_region")


def test_select_for_update_rejected():
    with pytest.raises(ValueError):
        guard_sql("SELECT * FROM fact_order FOR UPDATE")


def test_unparseable_sql_rejected():
    with pytest.raises(ValueError):
        guard_sql("SELEC FROM WHERE !!!")


def test_empty_sql_rejected():
    with pytest.raises(ValueError):
        guard_sql("   ")
