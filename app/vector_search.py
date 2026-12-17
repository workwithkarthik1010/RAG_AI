from sqlalchemy.orm import Session

from app.embeddings import embedding_service


def search_vector_chunks(
    db: Session,
    organization_id: int,
    chatbot_id: int,
    query: str,
    top_k: int = 5,
    similarity_threshold: float = 0.0,
) -> list[dict]:
    from app.main import KnowledgeChunk

    query = query.strip()
    if not query:
        raise ValueError("Search query is required")
    if top_k < 1 or top_k > 20:
        raise ValueError("Top-k must be between 1 and 20")
    if similarity_threshold < 0.0 or similarity_threshold > 1.0:
        raise ValueError("Similarity threshold must be between 0 and 1")

    has_searchable_chunks = (
        db.query(KnowledgeChunk.id)
        .filter(
            KnowledgeChunk.organization_id == organization_id,
            KnowledgeChunk.chatbot_id == chatbot_id,
            KnowledgeChunk.embedding_status == "completed",
            KnowledgeChunk.embedding.is_not(None),
        )
        .first()
        is not None
    )
    if not has_searchable_chunks:
        return []

    embedding = embedding_service.encode([query], input_type="query").vectors[0]
    distance = KnowledgeChunk.embedding.cosine_distance(embedding).label("distance")
    rows = (
        db.query(KnowledgeChunk, distance)
        .filter(
            KnowledgeChunk.organization_id == organization_id,
            KnowledgeChunk.chatbot_id == chatbot_id,
            KnowledgeChunk.embedding_status == "completed",
            KnowledgeChunk.embedding.is_not(None),
            (1.0 - distance) >= similarity_threshold,
        )
        .order_by(distance.asc())
        .limit(top_k)
        .all()
    )
    return [
        {
            "chunk_id": chunk.id,
            "knowledge_source_id": chunk.knowledge_source_id,
            "chunk_index": chunk.chunk_index,
            "chunk_text": chunk.chunk_text,
            "source_name": chunk.source_name,
            "source_type": chunk.source.source_type,
            "page_number": chunk.page_number,
            "source_location": chunk.source_location,
            "similarity": max(0.0, min(1.0, 1.0 - float(distance))),
            "distance": float(distance),
        }
        for chunk, distance in rows
    ]
