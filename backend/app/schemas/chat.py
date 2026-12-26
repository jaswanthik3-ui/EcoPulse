"""Pydantic schemas for the FAISS + Hugging Face RAG Sustainability Chatbot."""

from typing import List

from pydantic import BaseModel, Field, field_validator


class ChatAskRequest(BaseModel):
    """User question sent to the grounded sustainability RAG chatbot."""

    question: str = Field(min_length=2, max_length=1000)
    top_k: int = Field(default=4, ge=1, le=8)

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Question must be at least 2 characters long.")
        return cleaned


class ChatSource(BaseModel):
    """Retrieved sustainability document chunk cited in a chatbot answer."""

    document: str
    section: str
    excerpt: str
    score: float


class ChatAskResponse(BaseModel):
    """Grounded RAG response with citations and outside-KB honesty flag."""

    question: str
    answer: str
    grounded: bool
    sources: List[ChatSource] = Field(default_factory=list)
    follow_up_questions: List[str] = Field(default_factory=list)
    model: str


class ChatSourcesResponse(BaseModel):
    """Summary of sustainability documents currently indexed in FAISS."""

    documents: List[str]
    total_chunks: int
    embedding_model: str
    index_ready: bool


class ChatReindexResponse(BaseModel):
    """Result returned after rebuilding the FAISS sustainability vector index."""

    status: str
    documents: List[str]
    total_chunks: int
    embedding_model: str
