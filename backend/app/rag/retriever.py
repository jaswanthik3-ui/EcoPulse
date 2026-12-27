"""Lightweight pure-Python BM25 sustainability knowledge base retriever.

Replaces runtime PyTorch / SentenceTransformers / FAISS inference so EcoPulse
stays well within low-memory hosting limits (e.g., 512 MB Render instances)
while preserving exact document chunks, source citations, and grounded RAG.
"""

from collections import Counter
import json
import logging
import math
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_METADATA_FILENAME = "metadata.json"
_SKIP_FILENAMES = {"readme.md", "readme.txt"}
RETRIEVAL_MODEL_NAME = "bm25-pure-python"

# BM25 tuning parameters (standard Okapi BM25 defaults)
_BM25_K1 = 1.5
_BM25_B = 0.75

# Common English stopwords omitted from lexical matching.
# Short domain acronyms such as "ac" and "led" are intentionally kept.
_STOPWORDS = frozenset(
    {
        "a", "about", "above", "after", "again", "against", "all", "am", "an",
        "and", "any", "are", "as", "at", "be", "because", "been", "before",
        "being", "below", "between", "best", "both", "but", "by", "can",
        "could", "did", "do", "does", "doing", "down", "during", "each",
        "few", "for", "from", "further", "get", "give", "good", "got", "had",
        "has", "have", "having", "he", "help", "her", "here", "hers", "him",
        "his", "how", "i", "if", "in", "into", "is", "it", "its", "just",
        "know", "like", "make", "many", "may", "me", "might", "more", "most",
        "much", "must", "my", "need", "no", "nor", "not", "now", "of", "off",
        "on", "once", "only", "or", "other", "our", "out", "over", "own",
        "please", "same", "shall", "she", "should", "so", "some", "such",
        "tell", "than", "that", "the", "their", "them", "then", "there",
        "these", "they", "this", "those", "through", "to", "too", "under",
        "until", "up", "use", "using", "very", "want", "was", "way", "ways",
        "we", "were", "what", "when", "where", "which", "while", "who",
        "whom", "why", "will", "with", "would", "you", "your",
    }
)

# Light, domain-aware synonym expansion strictly for query terms (weighted lower).
_QUERY_SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "ac": ("air", "conditioner", "cooling"),
    "power": ("electricity", "energy"),
    "fridge": ("refrigerator",),
    "car": ("driving", "transport", "fuel"),
    "commute": ("transport", "public", "fuel"),
    "trash": ("waste", "plastic"),
    "garbage": ("waste", "plastic"),
    "tap": ("faucet", "leak", "water"),
    "bill": ("consumption", "electricity", "water"),
    "bulb": ("lighting", "led"),
    "co2": ("co2e", "carbon", "emission"),
    "gas": ("fuel", "petrol", "diesel"),
}

_cached_metadata: Optional[List[Dict[str, Any]]] = None
_cached_index: Optional[Dict[str, Any]] = None
_cached_index_dir: Optional[str] = None


def _resolve_dir(configured_path: str) -> Path:
    path = Path(configured_path)
    if path.is_absolute():
        return path
    backend_root = Path(__file__).resolve().parents[2]
    return backend_root / path


def _stem_token(token: str) -> str:
    """Apply conservative suffix stripping so common sustainability word forms match."""
    if len(token) <= 3 or token.isdigit():
        return token
    for suffix, min_len in (
        ("ization", 10),
        ("ation", 8),
        ("ition", 8),
        ("ments", 8),
        ("ment", 7),
        ("ness", 7),
        ("ities", 8),
        ("ity", 6),
        ("ing", 6),
        ("ies", 5),
        ("ied", 5),
        ("ers", 6),
        ("ion", 6),
        ("ed", 5),
        ("es", 5),
        ("s", 4),
    ):
        if token.endswith(suffix) and len(token) >= min_len:
            if suffix in ("ies", "ied"):
                return token[:-3] + "y"
            stem = token[: -len(suffix)]
            if len(stem) >= 3:
                return stem
    return token


def _tokenize(text: str) -> List[str]:
    """Tokenize text into normalized, stopword-filtered terms."""
    if not isinstance(text, str) or not text.strip():
        return []
    raw_tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [_stem_token(tok) for tok in raw_tokens if tok not in _STOPWORDS]


def _expand_query_terms(question: str) -> Dict[str, float]:
    """Return weighted query tokens (1.0 for exact terms, 0.45 for synonyms)."""
    if not isinstance(question, str) or not question.strip():
        return {}
    raw_tokens = [tok for tok in re.findall(r"[a-z0-9]+", question.lower()) if tok not in _STOPWORDS]
    weights: Dict[str, float] = {}
    for tok in raw_tokens:
        stemmed = _stem_token(tok)
        weights[stemmed] = max(weights.get(stemmed, 0.0), 1.0)
        for syn in _QUERY_SYNONYMS.get(tok, ()) or _QUERY_SYNONYMS.get(stemmed, ()):
            syn_stem = _stem_token(syn)
            if syn_stem not in weights:
                weights[syn_stem] = 0.45
    return weights


def _chunk_markdown(file_path: Path) -> List[Dict[str, Any]]:
    """Split a markdown/text document into section-preserving chunks."""
    text = file_path.read_text(encoding="utf-8").strip()
    if not text:
        return []

    doc_title = file_path.stem.replace("_", " ").title()
    current_section = "Overview"
    chunks: List[Dict[str, Any]] = []
    buffer: List[str] = []

    def _flush() -> None:
        content = " ".join(part.strip() for part in buffer if part.strip()).strip()
        if not content:
            return
        max_len = 800
        if len(content) <= max_len:
            chunks.append(
                {
                    "document": file_path.name,
                    "doc_title": doc_title,
                    "section": current_section,
                    "text": content,
                }
            )
        else:
            step = 650
            for start in range(0, len(content), step):
                segment = content[start : start + max_len].strip()
                if segment:
                    chunks.append(
                        {
                            "document": file_path.name,
                            "doc_title": doc_title,
                            "section": current_section,
                            "text": segment,
                        }
                    )

    for line in text.splitlines():
        heading_match = re.match(r"^(#{1,3})\s+(.+)$", line.strip())
        if heading_match:
            _flush()
            buffer = []
            level = len(heading_match.group(1))
            heading = heading_match.group(2).strip()
            if level == 1:
                doc_title = heading
                current_section = "Overview"
            else:
                current_section = heading
        elif not line.strip():
            if buffer and len(" ".join(buffer)) > 550:
                _flush()
                buffer = []
        else:
            buffer.append(line.strip())

    _flush()
    return chunks


def load_knowledge_chunks(documents_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Load and chunk all curated sustainability knowledge documents."""
    settings = get_settings()
    docs_path = documents_dir or _resolve_dir(settings.rag_documents_dir)
    if not docs_path.exists():
        logger.warning("RAG documents directory does not exist: %s", docs_path)
        return []

    chunks: List[Dict[str, Any]] = []
    for file_path in sorted(docs_path.iterdir()):
        if not file_path.is_file():
            continue
        if file_path.suffix.lower() not in (".md", ".txt"):
            continue
        if file_path.name.lower() in _SKIP_FILENAMES:
            continue
        chunks.extend(_chunk_markdown(file_path))

    return chunks


def _build_bm25_index(chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute lightweight in-memory BM25 statistics over the chunk list."""
    doc_term_freqs: List[Counter] = []
    doc_lengths: List[int] = []
    doc_freqs: Counter = Counter()

    for chunk in chunks:
        # Boost title and section terms modestly so topical queries rank accurately.
        weighted_text = (
            f"{chunk.get('doc_title', '')} "
            f"{chunk.get('section', '')} {chunk.get('section', '')} "
            f"{chunk.get('text', '')}"
        )
        tokens = _tokenize(weighted_text)
        tf = Counter(tokens)
        doc_term_freqs.append(tf)
        doc_lengths.append(len(tokens))
        for term in tf:
            doc_freqs[term] += 1

    num_docs = len(chunks)
    avg_dl = (sum(doc_lengths) / num_docs) if num_docs > 0 else 1.0
    idf: Dict[str, float] = {}
    for term, df in doc_freqs.items():
        idf[term] = math.log(((num_docs - df + 0.5) / (df + 0.5)) + 1.0)

    return {
        "num_docs": num_docs,
        "avg_dl": avg_dl,
        "doc_term_freqs": doc_term_freqs,
        "doc_lengths": doc_lengths,
        "idf": idf,
    }


def build_index(force: bool = False) -> Dict[str, Any]:
    """Build (or reload) the lightweight BM25 index and chunk metadata."""
    global _cached_index, _cached_metadata, _cached_index_dir

    settings = get_settings()
    index_dir = _resolve_dir(settings.faiss_index_dir)
    meta_path = index_dir / _METADATA_FILENAME

    if not force and meta_path.exists():
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        _cached_metadata = metadata
        _cached_index = _build_bm25_index(metadata)
        _cached_index_dir = str(index_dir)
        return {
            "documents": sorted({item["document"] for item in metadata}),
            "total_chunks": len(metadata),
            "embedding_model": RETRIEVAL_MODEL_NAME,
        }

    chunks = load_knowledge_chunks()
    if not chunks:
        raise RuntimeError("No sustainability knowledge documents found to index.")

    index_dir.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(chunks, indent=2), encoding="utf-8")

    _cached_metadata = chunks
    _cached_index = _build_bm25_index(chunks)
    _cached_index_dir = str(index_dir)

    logger.info(
        "Built lightweight BM25 sustainability index: %d chunks from %d documents.",
        len(chunks),
        len({c["document"] for c in chunks}),
    )
    return {
        "documents": sorted({item["document"] for item in chunks}),
        "total_chunks": len(chunks),
        "embedding_model": RETRIEVAL_MODEL_NAME,
    }


def _ensure_loaded() -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    settings = get_settings()
    index_dir = str(_resolve_dir(settings.faiss_index_dir))
    if (
        _cached_index is None
        or _cached_metadata is None
        or _cached_index_dir != index_dir
    ):
        build_index(force=False)
    assert _cached_index is not None and _cached_metadata is not None
    return _cached_index, _cached_metadata


def get_index_status() -> Dict[str, Any]:
    """Return index readiness and indexed document names with minimal memory usage."""
    settings = get_settings()
    index_dir = _resolve_dir(settings.faiss_index_dir)
    meta_path = index_dir / _METADATA_FILENAME

    if meta_path.exists():
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        return {
            "documents": sorted({item["document"] for item in metadata}),
            "total_chunks": len(metadata),
            "embedding_model": RETRIEVAL_MODEL_NAME,
            "index_ready": True,
        }

    chunks = load_knowledge_chunks()
    return {
        "documents": sorted({item["document"] for item in chunks}),
        "total_chunks": len(chunks),
        "embedding_model": RETRIEVAL_MODEL_NAME,
        "index_ready": bool(chunks),
    }


def retrieve_relevant_chunks(question: str, top_k: Optional[int] = None) -> List[Dict[str, Any]]:
    """Retrieve the top-k most relevant sustainability chunks via pure-Python BM25."""
    query_weights = _expand_query_terms(question)
    if not query_weights:
        return []

    settings = get_settings()
    k = top_k if top_k is not None else settings.rag_top_k
    index, metadata = _ensure_loaded()

    num_docs = index["num_docs"]
    if num_docs == 0:
        return []

    avg_dl = index["avg_dl"] or 1.0
    idf = index["idf"]
    doc_term_freqs = index["doc_term_freqs"]
    doc_lengths = index["doc_lengths"]

    scored: List[Tuple[float, int]] = []
    for idx in range(num_docs):
        tf = doc_term_freqs[idx]
        dl = doc_lengths[idx]
        dl_norm = 1.0 - _BM25_B + _BM25_B * (dl / avg_dl)

        bm25_raw = 0.0
        matched_exact = False
        for term, q_weight in query_weights.items():
            freq = tf.get(term, 0)
            if freq <= 0:
                continue
            if q_weight >= 1.0:
                matched_exact = True
            term_idf = idf.get(term, 0.0)
            numerator = freq * (_BM25_K1 + 1.0)
            denominator = freq + _BM25_K1 * dl_norm
            bm25_raw += q_weight * term_idf * (numerator / denominator)

        if bm25_raw <= 0.0:
            continue

        # Normalize BM25 score into (0, 1) cleanly so MIN_RELEVANCE_SCORE stays intuitive.
        # Slight penalty when only synonym terms matched without any exact token match.
        normalized = bm25_raw / (bm25_raw + 2.5)
        if not matched_exact:
            normalized *= 0.75

        scored.append((round(normalized, 4), idx))

    if not scored:
        return []

    scored.sort(key=lambda pair: pair[0], reverse=True)
    actual_k = min(max(1, k), len(scored))

    results: List[Dict[str, Any]] = []
    for score, idx in scored[:actual_k]:
        item = dict(metadata[idx])
        item["score"] = score
        results.append(item)

    return results
