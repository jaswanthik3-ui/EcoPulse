"""API routes for the FAISS + Hugging Face + Groq RAG Sustainability Chatbot."""

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.security import get_current_user
from app.schemas.auth import UserResponse
from app.schemas.chat import (
    ChatAskRequest,
    ChatAskResponse,
    ChatReindexResponse,
    ChatSourcesResponse,
)
from app.services.rag_service import (
    answer_sustainability_question,
    get_chat_sources,
    reindex_knowledge_base,
)
from app.services.recommendation_service import (
    RecommendationConfigError,
    RecommendationRateLimitError,
    RecommendationUpstreamError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["RAG Sustainability Chatbot"])


@router.post("/ask", response_model=ChatAskResponse)
async def ask_chatbot(
    payload: ChatAskRequest,
    current_user: UserResponse = Depends(get_current_user),
) -> ChatAskResponse:
    """Answer a sustainability question strictly grounded in the FAISS knowledge base."""
    try:
        return await answer_sustainability_question(
            question=payload.question,
            top_k=payload.top_k,
            user_id=current_user.id,
        )
    except RecommendationConfigError as error:
        logger.error("RAG chatbot configuration error: %s", error)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        )
    except RecommendationRateLimitError as error:
        logger.warning("RAG chatbot rate limited: %s", error)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(error),
        )
    except RecommendationUpstreamError as error:
        logger.error("RAG chatbot upstream error: %s", error)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        )
    except Exception as error:
        logger.exception("RAG chatbot unexpected error: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to process sustainability question right now.",
        )


@router.get("/sources", response_model=ChatSourcesResponse)
async def list_chat_sources(
    _current_user: UserResponse = Depends(get_current_user),
) -> ChatSourcesResponse:
    """List curated sustainability documents indexed for RAG retrieval."""
    return get_chat_sources()


@router.post("/reindex", response_model=ChatReindexResponse)
async def rebuild_chat_index(
    _current_user: UserResponse = Depends(get_current_user),
) -> ChatReindexResponse:
    """Rebuild the FAISS index from the sustainability knowledge documents."""
    try:
        return reindex_knowledge_base()
    except Exception as error:
        logger.error("Failed to rebuild FAISS index: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to rebuild knowledge base index.",
        )
