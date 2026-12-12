"""
问数结果精确缓存

只做精确命中：问题规范化后 hash 相同才返回缓存。
不做语义缓存——问数场景问题文本高度相似但 SQL 差一个时间条件/group by
结果就完全不同（如“销售总额” vs “销售总额同比增长”），
纯 embedding 相似度防不住误命中，返回错数比慢更糟。

内存 LRU + TTL，进程内共享；多实例部署时各进程独立缓存，可接受。
"""

import hashlib
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, Optional

# 末尾标点不影响问题语义，规范化时去掉
_TRAILING_PUNCT = "。．.？?！!；;，,、 "


def normalize_query(query: str) -> str:
    """规范化问题：去首尾空格、合并内部空白、去末尾标点。"""
    normalized = re.sub(r"\s+", " ", query.strip())
    return normalized.rstrip(_TRAILING_PUNCT)


def _cache_key(query: str) -> str:
    return hashlib.sha256(normalize_query(query).encode("utf-8")).hexdigest()


@dataclass
class CacheEntry:
    sql: Optional[str]
    data: Any
    stored_at: float


class QueryCache:
    """线程安全的 LRU + TTL 精确缓存。"""

    def __init__(
        self,
        ttl_seconds: float = 600,
        max_entries: int = 256,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self._clock = clock
        self._entries: OrderedDict[str, CacheEntry] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, query: str) -> Optional[CacheEntry]:
        key = _cache_key(query)
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if self._clock() - entry.stored_at > self.ttl_seconds:
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return entry

    def put(self, query: str, sql: Optional[str], data: Any) -> None:
        key = _cache_key(query)
        with self._lock:
            self._entries[key] = CacheEntry(sql=sql, data=data, stored_at=self._clock())
            self._entries.move_to_end(key)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
