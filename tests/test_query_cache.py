"""精确缓存单元测试：不连数据库、不调 LLM。"""

from app.services.query_cache import QueryCache, normalize_query


def test_normalize():
    assert normalize_query("  统计华北地区销售总额？ ") == "统计华北地区销售总额"
    assert normalize_query("统计  华北\n地区") == "统计 华北 地区"


def test_exact_hit_after_normalize():
    cache = QueryCache()
    cache.put("统计华北地区销售总额", "SELECT 1", [{"total": 100}])
    hit = cache.get(" 统计华北地区销售总额。")
    assert hit is not None
    assert hit.sql == "SELECT 1"
    assert hit.data == [{"total": 100}]


def test_different_query_miss():
    # 语义相近但问题不同必须不命中（这正是只做精确缓存的原因）
    cache = QueryCache()
    cache.put("统计华北地区销售总额", "SELECT 1", [1])
    assert cache.get("统计华北地区销售总额同比增长") is None
    assert cache.get("统计华南地区销售总额") is None


def test_ttl_expiry():
    now = [1000.0]
    cache = QueryCache(ttl_seconds=600, clock=lambda: now[0])
    cache.put("问题", "SELECT 1", [1])
    now[0] += 599
    assert cache.get("问题") is not None
    now[0] += 2
    assert cache.get("问题") is None


def test_lru_eviction():
    cache = QueryCache(max_entries=2)
    cache.put("问题一", "SELECT 1", [1])
    cache.put("问题二", "SELECT 2", [2])
    assert cache.get("问题一") is not None  # 摸一下，问题二变最久未用
    cache.put("问题三", "SELECT 3", [3])
    assert cache.get("问题二") is None
    assert cache.get("问题一") is not None
    assert cache.get("问题三") is not None


def test_put_overwrites():
    cache = QueryCache()
    cache.put("问题", "SELECT 1", [1])
    cache.put("问题", "SELECT 2", [2])
    assert cache.get("问题").sql == "SELECT 2"
