"""FAISS + Hugging Face (all-MiniLM-L6-v2) sustainability knowledge base retriever."""

import json
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

import faiss
import numpy as np

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_INDEX_FILENAME = "sustainability.index"
_METADATA_FILENAME = "metadata.json"
_SKIP_FILENAMES = {"readme.md", "readme.txt"}

_embedder: Any = None
_cached_index: Optional[faiss.Index] = None
_cached_metadata: Optional[List[Dict[str, Any]]] = None
_cached_index_dir: Optional[str] = None


def _resolve_dir(configured_path: str) -> Path:
    path = Path(configured_path)
    if path.is_absolute():
        return path
    backend_root = Path(__file__).resolve().parents[2]
    return backend_root / path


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
        # Keep very long sections split into ~800 char windows with small overlap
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


def _get_embedder():
    """Lazy-load the Hugging Face sentence-transformers embedding model."""
    global _embedder
    if _embedder is None:
        from sentence_transformers import SentenceTransformer

        settings = get_settings()
        logger.info("Loading embedding model: %s", settings.embedding_model_name)
        _embedder = SentenceTransformer(settings.embedding_model_name)
    return _embedder


def _embed_texts(texts: List[str]) -> np.ndarray:
    """Encode texts into L2-normalized float32 vectors for cosine similarity."""
    model = _get_embedder()
    vectors = model.encode(
        texts,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    return np.asarray(vectors, dtype="float32")


def build_index(force: bool = False) -> Dict[str, Any]:
    """Build (or reload) the FAISS index and persist it with chunk metadata."""
    global _cached_index, _cached_metadata, _cached_index_dir

    settings = get_settings()
    index_dir = _resolve_dir(settings.faiss_index_dir)
    index_path = index_dir / _INDEX_FILENAME
    meta_path = index_dir / _METADATA_FILENAME

    if not force and index_path.exists() and meta_path.exists():
        index = faiss.read_index(str(index_path))
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        _cached_index = index
        _cached_metadata = metadata
        _cached_index_dir = str(index_dir)
        return {
            "documents": sorted({item["document"] for item in metadata}),
            "total_chunks": len(metadata),
            "embedding_model": settings.embedding_model_name,
        }

    chunks = load_knowledge_chunks()
    if not chunks:
        raise RuntimeError("No sustainability knowledge documents found to index.")

    texts = [
        f"{chunk['doc_title']} - {chunk['section']}: {chunk['text']}"
        for chunk in chunks
    ]
    embeddings = _embed_texts(texts)
    dimension = embeddings.shape[1]

    index = faiss.IndexFlatIP(dimension)
    index.add(embeddings)

    index_dir.mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, str(index_path))
    meta_path.write_text(json.dumps(chunks, indent=2), encoding="utf-8")

    _cached_index = index
    _cached_metadata = chunks
    _cached_index_dir = str(index_dir)

    logger.info(
        "Built FAISS sustainability index: %d chunks from %d documents.",
        len(chunks),
        len({c["document"] for c in chunks}),
    )
    return {
        "documents": sorted({item["document"] for item in chunks}),
        "total_chunks": len(chunks),
        "embedding_model": settings.embedding_model_name,
    }


def _ensure_loaded() -> tuple[faiss.Index, List[Dict[str, Any]]]:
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
    """Return index readiness and indexed document names without loading Torch."""
    settings = get_settings()
    index_dir = _resolve_dir(settings.faiss_index_dir)
    index_path = index_dir / _INDEX_FILENAME
    meta_path = index_dir / _METADATA_FILENAME

    if index_path.exists() and meta_path.exists():
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        return {
            "documents": sorted({item["document"] for item in metadata}),
            "total_chunks": len(metadata),
            "embedding_model": settings.embedding_model_name,
            "index_ready": True,
        }

    chunks = load_knowledge_chunks()
    return {
        "documents": sorted({item["document"] for item in chunks}),
        "total_chunks": len(chunks),
        "embedding_model": settings.embedding_model_name,
        "index_ready": False,
    }


def retrieve_relevant_chunks(question: str, top_k: Optional[int] = None) -> List[Dict[str, Any]]:
    """Retrieve the top-k most semantically relevant sustainability chunks via FAISS."""
    settings = get_settings()
    k = top_k if top_k is not None else settings.rag_top_k
    index, metadata = _ensure_loaded()

    query_vec = _embed_texts([question])
    actual_k = min(max(1, k), len(metadata))
    scores, indices = index.search(query_vec, actual_k)

    results: List[Dict[str, Any]] = []
    for score, idx in zip(scores[0].tolist(), indices[0].tolist()):
        if idx < 0 or idx >= len(metadata):
            continue
        item = dict(metadata[idx])
        item["score"] = round(float(score), 4)
        results.append(item)

    return results
