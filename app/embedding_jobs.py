from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.embeddings import EMBEDDING_MODEL, embedding_service


def embedding_summary(db: Session, organization_id: int, chatbot_id: int, source_id: int | None = None) -> dict:
    from app.main import KnowledgeChunk

    query = db.query(
        func.count(KnowledgeChunk.id).label("total"),
        func.count(KnowledgeChunk.id).filter(
            KnowledgeChunk.embedding_status == "completed"
        ).label("completed"),
        func.count(KnowledgeChunk.id).filter(
            KnowledgeChunk.embedding_status == "pending"
        ).label("pending"),
        func.count(KnowledgeChunk.id).filter(
            KnowledgeChunk.embedding_status == "processing"
        ).label("processing"),
        func.count(KnowledgeChunk.id).filter(
            KnowledgeChunk.embedding_status == "failed"
        ).label("failed"),
    ).filter(
        KnowledgeChunk.organization_id == organization_id,
        KnowledgeChunk.chatbot_id == chatbot_id,
    )
    if source_id is not None:
        query = query.filter(KnowledgeChunk.knowledge_source_id == source_id)
    row = query.one()
    return {
        "total": row.total,
        "completed": row.completed,
        "pending": row.pending,
        "processing": row.processing,
        "failed": row.failed,
        "status": (
            "completed"
            if row.completed == row.total
            else "processing"
            if row.processing
            else "failed"
            if row.failed
            else "pending"
        ),
    }


def embed_pending_chunks(
    db: Session,
    organization_id: int | None = None,
    chatbot_id: int | None = None,
    source_id: int | None = None,
    batch_size: int = 32,
) -> dict:
    from app.main import KnowledgeChunk

    query = db.query(KnowledgeChunk).filter(
        KnowledgeChunk.embedding_status == "pending",
        KnowledgeChunk.embedding.is_(None),
    )
    if organization_id is not None:
        query = query.filter(KnowledgeChunk.organization_id == organization_id)
    if chatbot_id is not None:
        query = query.filter(KnowledgeChunk.chatbot_id == chatbot_id)
    if source_id is not None:
        query = query.filter(KnowledgeChunk.knowledge_source_id == source_id)

    chunks = (
        query.order_by(KnowledgeChunk.id.asc())
        .with_for_update(skip_locked=True)
        .limit(batch_size)
        .all()
    )
    if not chunks:
        return {"completed": 0, "failed": 0, "skipped": 0}

    chunk_ids = [chunk.id for chunk in chunks]
    for chunk in chunks:
        chunk.embedding_status = "processing"
        chunk.embedding_error = None
    db.commit()

    completed = 0
    failed = 0
    try:
        result = embedding_service.encode(
            [chunk.chunk_text for chunk in chunks],
            input_type="document",
        )
        for chunk, vector in zip(chunks, result.vectors):
            chunk.embedding = vector
            chunk.embedding_model = result.model
            chunk.embedding_status = "completed"
            chunk.embedding_generated_at = datetime.now(timezone.utc)
            chunk.embedding_error = None
            completed += 1
        db.commit()
    except Exception as error:
        for chunk in chunks:
            chunk.embedding = None
            chunk.embedding_model = EMBEDDING_MODEL
            chunk.embedding_status = "failed"
            chunk.embedding_error = str(error)[:2000]
            failed += 1
        db.commit()

    return {"completed": completed, "failed": failed, "skipped": 0, "chunk_ids": chunk_ids}


def embed_all_pending_chunks(
    db: Session,
    organization_id: int | None = None,
    chatbot_id: int | None = None,
    source_id: int | None = None,
    batch_size: int = 32,
) -> dict:
    totals = {"completed": 0, "failed": 0, "skipped": 0}
    while True:
        result = embed_pending_chunks(
            db,
            organization_id=organization_id,
            chatbot_id=chatbot_id,
            source_id=source_id,
            batch_size=batch_size,
        )
        totals["completed"] += result["completed"]
        totals["failed"] += result["failed"]
        totals["skipped"] += result["skipped"]
        if result["completed"] == 0 and result["failed"] == 0:
            break
    return totals


def retry_failed_embeddings(
    db: Session,
    organization_id: int,
    chatbot_id: int,
    source_id: int | None = None,
) -> dict:
    from app.main import KnowledgeChunk

    query = db.query(KnowledgeChunk).filter(
        KnowledgeChunk.organization_id == organization_id,
        KnowledgeChunk.chatbot_id == chatbot_id,
        KnowledgeChunk.embedding_status == "failed",
    )
    if source_id is not None:
        query = query.filter(KnowledgeChunk.knowledge_source_id == source_id)
    query.update(
        {
            KnowledgeChunk.embedding_status: "pending",
            KnowledgeChunk.embedding_error: None,
        },
        synchronize_session=False,
    )
    db.commit()
    return embed_all_pending_chunks(
        db,
        organization_id=organization_id,
        chatbot_id=chatbot_id,
        source_id=source_id,
    )
