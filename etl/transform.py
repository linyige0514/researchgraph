"""Transform: raw OpenAlex works -> normalized documents and typed edges (JSONL)."""
from __future__ import annotations

import logging
from pathlib import Path

from .common import (DOC_COLLECTIONS, EDGE_COLLECTIONS, EDGE_UNIQUE_FIELDS, append_jsonl,
                     canonical_url, edge_key, parse_openalex_id, read_jsonl, run_dir,
                     sha256_text, short_id, utc_now, write_json, write_jsonl)

log = logging.getLogger(__name__)


def reconstruct_abstract(inv: dict | None) -> str | None:
    """OpenAlex abstract_inverted_index -> plain text. None when absent (never invented)."""
    if not inv or not isinstance(inv, dict):
        return None
    positions: list[tuple[int, str]] = []
    for word, idxs in inv.items():
        for i in idxs or []:
            if isinstance(i, int):
                positions.append((i, word))
    if not positions:
        return None
    positions.sort()
    text = " ".join(w for _, w in positions).strip()
    return text or None


def build_embedding_text(title: str | None, abstract: str | None) -> str | None:
    title = (title or "").strip()
    abstract = (abstract or "").strip()
    if title and abstract:
        return f"{title}\n\n{abstract}"
    return title or abstract or None


def _clean_str(v) -> str | None:
    if isinstance(v, str):
        v = " ".join(v.split())
        return v or None
    return None


def _int_or_none(v) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


class _Builder:
    def __init__(self, run_id: str, ingested_at: str, quarantine_path: Path):
        self.run_id = run_id
        self.now = ingested_at
        self.qpath = quarantine_path
        self.docs: dict[str, dict[str, dict]] = {c: {} for c in DOC_COLLECTIONS}
        self.edges: dict[str, dict[str, dict]] = {e: {} for e in EDGE_COLLECTIONS}
        self.embed_inputs: list[dict] = []
        self.quarantine_counts: dict[str, int] = {}

    def quarantine(self, reason: str, record: dict) -> None:
        self.quarantine_counts[reason] = self.quarantine_counts.get(reason, 0) + 1
        append_jsonl(self.qpath, {"reason": reason, "run_id": self.run_id, "record": record})

    def _base(self, key: str, source_updated_date=None) -> dict:
        return {"_key": key, "openalex_id": canonical_url(key), "ingested_at": self.now,
                "source_updated_date": _clean_str(source_updated_date), "last_seen_run_id": self.run_id}

    def merge_doc(self, coll: str, doc: dict) -> None:
        """Insert or fill nulls from later observations (first non-null value wins)."""
        cur = self.docs[coll].get(doc["_key"])
        if cur is None:
            self.docs[coll][doc["_key"]] = doc
            return
        for k, v in doc.items():
            if cur.get(k) is None and v is not None:
                cur[k] = v

    def add_edge(self, name: str, frm: str, to: str, **attrs) -> None:
        e = {"_from": frm, "_to": to, **attrs}
        e["_key"] = edge_key(e[f] for f in EDGE_UNIQUE_FIELDS[name])
        e["ingested_at"] = self.now
        e["last_seen_run_id"] = self.run_id
        if e["_key"] in self.edges[name]:
            return  # duplicate tuple; first observation kept
        self.edges[name][e["_key"]] = e

    # -- entity builders ---------------------------------------------------
    def paper_core(self, w: dict, key: str) -> None:
        title = _clean_str(w.get("title") or w.get("display_name"))
        abstract = reconstruct_abstract(w.get("abstract_inverted_index"))
        doc = self._base(key, w.get("updated_date"))
        doc.update({
            "title": title,
            "publication_year": _int_or_none(w.get("publication_year")),
            "publication_date": _clean_str(w.get("publication_date")),
            "doi": _clean_str(w.get("doi")),
            "abstract_text": abstract,
            "cited_by_count": _int_or_none(w.get("cited_by_count")),
            "work_type": _clean_str(w.get("type")),
            "is_external": False,
            "is_stub": False,
            "is_active": True,
            "embedding": None,
            "embedding_model": None,
            "embedding_text_hash": None,
            "embedding_updated_at": None,
        })
        self.docs["papers"][key] = doc  # core record always authoritative
        text = build_embedding_text(title, abstract)
        if text:
            self.embed_inputs.append({"_key": key, "text": text, "hash": sha256_text(text),
                                      "has_abstract": abstract is not None})

    def paper_stub(self, key: str, meta: dict | None = None) -> None:
        if key in self.docs["papers"]:
            return
        meta = meta or {}
        doc = self._base(key, meta.get("updated_date"))
        doc.update({
            "title": _clean_str(meta.get("title")),
            "publication_year": _int_or_none(meta.get("publication_year")),
            "publication_date": _clean_str(meta.get("publication_date")),
            "doi": _clean_str(meta.get("doi")),
            "abstract_text": None,
            "cited_by_count": _int_or_none(meta.get("cited_by_count")),
            "work_type": _clean_str(meta.get("type")),
            "is_external": True,
            "is_stub": True,
            "is_active": False,
            "embedding": None,
            "embedding_model": None,
            "embedding_text_hash": None,
            "embedding_updated_at": None,
        })
        self.docs["papers"][key] = doc

    def work(self, w: dict, core_keys: set[str], stub_meta: dict[str, dict]) -> None:
        key = parse_openalex_id(w.get("id"), "W")
        if not key:
            self.quarantine("invalid_work_id", {"id": w.get("id")})
            return
        self.paper_core(w, key)
        paper_h = f"papers/{key}"
        year = _int_or_none(w.get("publication_year"))

        # Authorships -> authors, institutions, WROTE, AFFILIATED_WITH
        for a in w.get("authorships") or []:
            author = a.get("author") or {}
            akey = parse_openalex_id(author.get("id"), "A")
            if not akey:
                self.quarantine("authorship_missing_or_invalid_author_id",
                                {"paper": key, "author": author})
                continue
            adoc = self._base(akey)
            adoc.update({"display_name": _clean_str(author.get("display_name")),
                         "orcid": _clean_str(author.get("orcid"))})
            self.merge_doc("authors", adoc)
            self.add_edge("WROTE", f"authors/{akey}", paper_h,
                          author_position=_clean_str(a.get("author_position")),
                          is_corresponding=a.get("is_corresponding")
                          if isinstance(a.get("is_corresponding"), bool) else None)
            for inst in a.get("institutions") or []:
                ikey = parse_openalex_id(inst.get("id"), "I")
                if not ikey:
                    self.quarantine("institution_missing_or_invalid_id",
                                    {"paper": key, "author": akey, "institution": inst})
                    continue
                idoc = self._base(ikey)
                idoc.update({"display_name": _clean_str(inst.get("display_name")),
                             "country_code": _clean_str(inst.get("country_code")),
                             "institution_type": _clean_str(inst.get("type"))})
                self.merge_doc("institutions", idoc)
                self.add_edge("AFFILIATED_WITH", f"authors/{akey}", f"institutions/{ikey}",
                              evidence_paper_id=key, publication_year=year)

        # Topics -> topics, HAS_TOPIC
        for t in w.get("topics") or []:
            tkey = parse_openalex_id(t.get("id"), "T")
            if not tkey:
                self.quarantine("topic_invalid_id", {"paper": key, "topic": t.get("id")})
                continue
            tdoc = self._base(tkey)
            tdoc.update({"display_name": _clean_str(t.get("display_name")),
                         "subfield_id": short_id((t.get("subfield") or {}).get("id")),
                         "field_id": short_id((t.get("field") or {}).get("id")),
                         "domain_id": short_id((t.get("domain") or {}).get("id"))})
            self.merge_doc("topics", tdoc)
            score = t.get("score")
            self.add_edge("HAS_TOPIC", paper_h, f"topics/{tkey}",
                          score=float(score) if isinstance(score, (int, float)) else None)

        # Primary source -> sources, PUBLISHED_IN (0..1)
        src = ((w.get("primary_location") or {}).get("source")) or {}
        skey = parse_openalex_id(src.get("id"), "S")
        if skey:
            sdoc = self._base(skey)
            sdoc.update({"display_name": _clean_str(src.get("display_name")),
                         "source_type": _clean_str(src.get("type")),
                         "issn_l": _clean_str(src.get("issn_l"))})
            self.merge_doc("sources", sdoc)
            self.add_edge("PUBLISHED_IN", paper_h, f"sources/{skey}", primary_location=True)

        # References -> CITES (+ external stubs)
        for ref in w.get("referenced_works") or []:
            rkey = parse_openalex_id(ref, "W")
            if not rkey:
                self.quarantine("reference_invalid_id", {"paper": key, "reference": ref})
                continue
            if rkey == key:
                self.quarantine("self_citation", {"paper": key})
                continue
            if rkey not in core_keys:
                self.paper_stub(rkey, stub_meta.get(rkey))
            self.add_edge("CITES", paper_h, f"papers/{rkey}", origin_work_id=key)


def run_transform(cfg: dict, run_id: str) -> dict:
    rdir = run_dir(cfg, run_id)
    qpath = rdir / "quarantine.jsonl"
    if qpath.exists():
        qpath.unlink()  # transform is a pure function of the raw data; rebuild each time
    works = list(read_jsonl(rdir / "works_core.jsonl"))
    if not works:
        raise SystemExit(f"No works_core.jsonl in {rdir}; run extract first.")
    # Deterministic processing order
    works.sort(key=lambda w: int((parse_openalex_id(w.get("id"), "W") or "W0")[1:]))
    core_keys = {k for w in works if (k := parse_openalex_id(w.get("id"), "W"))}
    stub_meta = {k: s for s in read_jsonl(rdir / "stubs_enriched.jsonl")
                 if (k := parse_openalex_id(s.get("id"), "W"))}

    b = _Builder(run_id, utc_now(), qpath)
    seen: set[str] = set()
    for w in works:
        k = parse_openalex_id(w.get("id"), "W")
        if k in seen:
            b.quarantine("duplicate_core_work", {"id": w.get("id")})
            continue
        seen.add(k)
        b.work(w, core_keys, stub_meta)

    out = rdir / "normalized"
    counts = {}
    for c, docs in b.docs.items():
        counts[c] = write_jsonl(out / f"{c}.jsonl", sorted(docs.values(), key=lambda d: d["_key"]))
    for e, edges in b.edges.items():
        counts[e] = write_jsonl(out / f"{e}.jsonl", sorted(edges.values(), key=lambda d: d["_key"]))
    write_jsonl(rdir / "embed_inputs.jsonl", b.embed_inputs)
    report = {"run_id": run_id, "input_works": len(works), "output_counts": counts,
              "core_papers": sum(1 for d in b.docs["papers"].values() if not d["is_external"]),
              "stub_papers": sum(1 for d in b.docs["papers"].values() if d["is_stub"]),
              "core_with_abstract": sum(1 for i in b.embed_inputs if i["has_abstract"]),
              "core_embeddable": len(b.embed_inputs),
              "quarantine": b.quarantine_counts}
    write_json(rdir / "transform_report.json", report)
    log.info("Transform: %s", counts)
    return report
