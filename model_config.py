"""Immutable model references used by runtime and index compatibility checks."""
from dataclasses import dataclass
import os
import re

DEFAULT_EMBED="BAAI/bge-small-en-v1.5"
DEFAULT_EMBED_REVISION="5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
DEFAULT_RERANK="BAAI/bge-reranker-base"
DEFAULT_RERANK_REVISION="2cfc18c9415c912f9d8155881c133215df768a70"

@dataclass(frozen=True)
class ModelSpec:
    name: str
    revision: str
    @property
    def identity(self):
        return self.name+"@"+self.revision

def resolve(prefix, default_name, default_revision):
    name=os.getenv(prefix+"_MODEL",default_name)
    revision=os.getenv(prefix+"_REVISION")
    if revision is None and name==default_name:
        revision=default_revision
    if not name.strip() or not revision or not re.fullmatch(r"[0-9a-f]{40}",revision):
        raise ValueError(prefix+" model requires an immutable 40-character lowercase Git commit revision")
    return ModelSpec(name,revision)

def embedding_spec():
    return resolve("EMBED",DEFAULT_EMBED,DEFAULT_EMBED_REVISION)

def reranker_spec():
    return resolve("RERANK",DEFAULT_RERANK,DEFAULT_RERANK_REVISION)
