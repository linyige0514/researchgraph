"""Embed: title + abstract -> vectors (local sentence-transformers or OpenAI), reused when text/model unchanged."""
from __future__ import annotations

import logging
import os
import time
from typing import Callable

from .common import append_jsonl, data_dir, read_jsonl, run_dir, utc_now, write_json, write_jsonl

log = logging.getLogger(__name__)
MAX_CHARS = 24000  # local models truncate to their own limit; OpenAI allows 8,191 tokens

Embedder = Callable[[list[str]], list[list[float]]]


def openai_embedder(model: str, dimension: int | None = None) -> Embedder:
    from openai import OpenAI
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    def embed(texts: list[str]) -> list[list[float]]:
        for attempt in range(6):
            try:
                resp = client.embeddings.create(model=model, input=texts)
                return [d.embedding for d in sorted(resp.data, key=lambda d: d.index)]
            except Exception as e:  # rate limits / transient errors
                wait = 2 ** attempt
                log.warning("Embedding batch failed (%s); retry in %ss", e, wait)
                time.sleep(wait)
        raise RuntimeError("Embedding failed after retries")
    return embed


def local_embedder(model: str) -> Embedder:
    """Free, offline sentence-transformers model (downloaded once from Hugging Face).
    Vectors are L2-normalized, so cosine similarity works directly."""
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as e:
        raise SystemExit("sentence-transformers is not installed: pip install sentence-transformers") from e
    st = SentenceTransformer(model)

    def embed(texts: list[str]) -> list[list[float]]:
        vecs = st.encode(texts, batch_size=len(texts), normalize_embeddings=True,
                         show_progress_bar=False)
        return [[float(x) for x in v] for v in vecs]
    return embed


def make_embedder(ec: dict) -> Embedder:
    provider = ec.get("provider", "openai")
    if provider == "local":
        return local_embedder(ec["model"])
    if provider == "openai":
        return openai_embedder(ec["model"])
    raise SystemExit(f"Unknown embedding.provider {provider!r}; use 'local' or 'openai'")


def run_embed(cfg: dict, run_id: str, embedder: Embedder | None = None) -> dict:
    ec = cfg["embedding"]
    rdir = run_dir(cfg, run_id)
    if not ec.get("enabled", True):
        log.info("Embedding disabled in config; skipping")
        return {"skipped": True}
    model, dim, bs = ec["model"], int(ec["dimension"]), int(ec.get("batch_size", 100))
    embedder = embedder or make_embedder(ec)

    valid_core = {d["_key"] for d in read_jsonl(rdir / "validated" / "papers.jsonl")
                  if not d["is_external"]}
    inputs = [i for i in read_jsonl(rdir / "embed_inputs.jsonl") if i["_key"] in valid_core]

    cache_path = data_dir(cfg) / "embedding_cache.jsonl"
    cache = {c["_key"]: c for c in read_jsonl(cache_path)}  # last line per key wins

    reused, todo = [], []
    for i in inputs:
        c = cache.get(i["_key"])
        if c and c["hash"] == i["hash"] and c["model"] == model and len(c["vector"]) == dim:
            reused.append(i["_key"])
        else:
            todo.append(i)

    for start in range(0, len(todo), bs):
        batch = todo[start:start + bs]
        vectors = embedder([b["text"][:MAX_CHARS] for b in batch])
        if len(vectors) != len(batch):
            raise RuntimeError("Embedding API returned a different number of vectors")
        now = utc_now()
        for b, v in zip(batch, vectors):
            if len(v) != dim:
                raise RuntimeError(f"Vector dimension {len(v)} != configured {dim} for {model}")
            row = {"_key": b["_key"], "hash": b["hash"], "model": model, "vector": v, "updated_at": now}
            cache[b["_key"]] = row
            append_jsonl(cache_path, row)  # incremental, so an interrupted run resumes
        log.info("Embedded %d/%d", min(start + bs, len(todo)), len(todo))

    out = []
    for i in inputs:
        c = cache[i["_key"]]
        out.append({"_key": i["_key"], "embedding": c["vector"], "embedding_model": model,
                    "embedding_text_hash": c["hash"], "embedding_updated_at": c["updated_at"]})
    write_jsonl(rdir / "embeddings.jsonl", out)
    report = {"model": model, "dimension": dim, "embedded": len(out),
              "generated": len(todo), "reused": len(reused),
              "core_without_text": len(valid_core) - len(inputs)}
    write_json(rdir / "embed_report.json", report)
    log.info("Embed: %s", report)
    return report
