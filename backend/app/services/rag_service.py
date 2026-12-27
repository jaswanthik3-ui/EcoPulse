"""Grounded RAG sustainability chatbot service (FAISS + HF + Groq)."""

import json
import logging
from typing import Any, Dict, List, Optional

from app.core.observability import trace_llm_event
from app.rag.retriever import build_index, get_index_status, retrieve_relevant_chunks
from app.schemas.chat import (
    ChatAskResponse,
    ChatReindexResponse,
    ChatSource,
    ChatSourcesResponse,
)
from app.services.recommendation_service import (
    RecommendationConfigError,
    RecommendationUpstreamError,
    call_groq_llm,
    extract_json_object,
    is_groq_api_key_configured,
)
from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Minimum cosine similarity score (all-MiniLM-L6-v2) required to consider context relevant
MIN_RELEVANCE_SCORE = 0.28


def _format_excerpt(text: str, max_chars: int = 240) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 3].rstrip() + "..."


def _build_rag_prompts(question: str, chunks: List[Dict[str, Any]]) -> tuple[str, str]:
    context_blocks = []
    for i, chunk in enumerate(chunks, start=1):
        context_blocks.append(
            f"[Source {i}: {chunk['document']} — {chunk['section']}]\n{chunk['text']}"
        )
    context_text = "\n\n".join(context_blocks)

    system_prompt = (
        "You are EcoPulse's grounded sustainability assistant. Answer the user's question "
        "STRICTLY using the retrieved knowledge-base context provided below.\n\n"
        "Strict rules:\n"
        "1. Rely ONLY on facts contained in the provided sources. Do not invent emission "
        "factors, statistics, or external facts.\n"
        "2. If the provided context does not fully answer the question, state clearly "
        "what is outside the EcoPulse knowledge base.\n"
        "3. Cite relevant source filenames or sections naturally (e.g., electricity_efficiency.md).\n"
        "4. Return strictly valid JSON with keys:\n"
        "   - 'answer': concise, helpful grounded answer (2-5 sentences or short bullets).\n"
        "   - 'follow_up_questions': array of up to 3 relevant sustainability follow-up questions."
    )

    user_prompt = (
        f"Retrieved Sustainability Context:\n{context_text}\n\n"
        f"User Question: {question}"
    )
    return system_prompt, user_prompt


async def answer_sustainability_question(
    question: str,
    top_k: int = 4,
    user_id: Optional[str] = None,
) -> ChatAskResponse:
    """Retrieve relevant sustainability chunks and answer with Groq LLM."""
    chunks = retrieve_relevant_chunks(question=question, top_k=top_k)

    # Filter to chunks meeting minimum cosine similarity
    relevant = [c for c in chunks if c.get("score", 0.0) >= MIN_RELEVANCE_SCORE]
    if not relevant:
        return ChatAskResponse(
            question=question,
            answer=(
                "I couldn't find relevant information for that question in the EcoPulse "
                "sustainability knowledge base. I can help with topics such as electricity "
                "efficiency, water conservation, fuel reduction, plastic and waste segregation, "
                "food waste reduction, and EcoPulse's carbon accounting methodology."
            ),
            grounded=False,
            sources=[],
            follow_up_questions=[
                "How can I reduce household electricity consumption?",
                "What emission factors does EcoPulse use?",
                "How can I reduce food waste and start composting?",
            ],
            model="knowledge-base-filter",
        )

    settings = get_settings()
    if not is_groq_api_key_configured(settings.groq_api_key):
        raise RecommendationConfigError(
            "Groq API key is not configured. Set a valid GROQ_API_KEY in backend/.env."
        )

    system_prompt, user_prompt = _build_rag_prompts(question, relevant)
    raw_content, model_used = await call_groq_llm(system_prompt, user_prompt)

    try:
        parsed = extract_json_object(raw_content)
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        logger.error(
            "RAG chatbot returned invalid JSON from model=%s: %s (len=%d)",
            model_used,
            type(exc).__name__,
            len(raw_content or "") if isinstance(raw_content, str) else 0,
        )
        raise RecommendationUpstreamError(
            "AI assistant returned an invalid JSON response. Please try again."
        ) from exc

    if not isinstance(parsed, dict):
        logger.error(
            "RAG chatbot returned unexpected JSON type=%s from model=%s",
            type(parsed).__name__,
            model_used,
        )
        raise RecommendationUpstreamError(
            "AI assistant returned an unexpected response structure. Please try again."
        )

    raw_answer = parsed.get("answer", "")
    if isinstance(raw_answer, list):
        answer = "\n".join(str(part).strip() for part in raw_answer if str(part).strip()).strip()
    else:
        answer = str(raw_answer).strip()
    if not answer:
        logger.error(
            "RAG chatbot returned empty answer from model=%s (keys=%s)",
            model_used,
            sorted(parsed.keys()),
        )
        raise RecommendationUpstreamError(
            "AI assistant returned an empty answer. Please try again."
        )

    raw_follow_ups = parsed.get("follow_up_questions")
    if isinstance(raw_follow_ups, str):
        follow_ups = [raw_follow_ups.strip()] if raw_follow_ups.strip() else []
    elif isinstance(raw_follow_ups, list):
        follow_ups = [str(q).strip() for q in raw_follow_ups if str(q).strip()][:3]
    else:
        follow_ups = []

    sources = [
        ChatSource(
            document=chunk["document"],
            section=chunk["section"],
            excerpt=_format_excerpt(chunk["text"]),
            score=chunk["score"],
        )
        for chunk in relevant
    ]

    trace_llm_event(
        name="rag_chat_ask",
        user_id=user_id,
        metadata={
            "model": model_used,
            "sources_count": len(sources),
            "top_score": sources[0].score if sources else 0.0,
        },
    )

    return ChatAskResponse(
        question=question,
        answer=answer,
        grounded=True,
        sources=sources,
        follow_up_questions=follow_ups,
        model=model_used,
    )


def get_chat_sources() -> ChatSourcesResponse:
    """Return status and list of documents available for the RAG chatbot."""
    status = get_index_status()
    return ChatSourcesResponse(**status)


def reindex_knowledge_base() -> ChatReindexResponse:
    """Force a rebuild of the FAISS vector index from knowledge documents."""
    result = build_index(force=True)
    return ChatReindexResponse(status="reindexed", **result)
