from dataclasses import dataclass,field
from pathlib import Path
from typing import Optional
from omegaconf import OmegaConf



@dataclass
class File:
    enable: bool
    level: str
    path: str
    rotation: str
    retention: str



@dataclass
class Console:
    enable: bool
    level: str



@dataclass
class LoggingConfig:
    file: File
    console: Console



@dataclass
class DBConfig:
    host: str
    port: int
    user: str
    password: str
    database: str


@dataclass
class QdrantConfig:
    host: str
    port: int
    embedding_size: int



@dataclass
class EmbeddingConfig:
    api_key: str
    base_url: str
    model: str



"""
@dataclass
class ESConfig:
    host: str
    port: int
    index_name: str
"""

@dataclass
class LLMConfig:
    model_name: str
    api_key: str
    base_url: str


@dataclass
class CacheConfig:
    # 问数结果精确缓存；全部有默认值，旧版 app_config.yaml 不写 cache 段也能跑
    enable: bool = True
    ttl_seconds: int = 600
    max_entries: int = 256


@dataclass
class AppConfig:
    logging: LoggingConfig
    db_meta: DBConfig
    db_dw: DBConfig
    qdrant: QdrantConfig
    embedding: EmbeddingConfig
    #es: ESConfig
    llm: LLMConfig
    cache: CacheConfig = field(default_factory=CacheConfig)




config_file = Path(__file__).parents[2] / 'conf' / 'app_config.yaml'


context = OmegaConf.load(config_file)


schema = OmegaConf.structured(AppConfig)


app_config: AppConfig = OmegaConf.to_object(OmegaConf.merge(schema, context))

if __name__ == '__main__':

    #print(app_config.es.host)

    print("Qdrant Host:", app_config.embedding.base_url)

    # print("Embedding Model:", app_config.embedding.model)
