import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import SessionLocal
from app.embedding_jobs import embed_all_pending_chunks
from app.embeddings import embedding_service
from app.main import KnowledgeChunk, KnowledgeSource, process_knowledge_source


def reprocess_oversized_sources(db) -> int:
    source_ids = [
        row[0]
        for row in db.query(KnowledgeChunk.knowledge_source_id)
        .filter(
            KnowledgeChunk.embedding_status.in_(["pending", "failed"]),
            KnowledgeChunk.embedding.is_(None),
        )
        .distinct()
        .all()
    ]
    reprocessed = 0
    for source_id in source_ids:
        chunks = db.query(KnowledgeChunk).filter(
            KnowledgeChunk.knowledge_source_id == source_id
        ).all()
        if not any(
            len(embedding_service.tokenizer.encode(chunk.chunk_text, add_special_tokens=False))
            > 512
            for chunk in chunks
        ):
            continue
        source = db.query(KnowledgeSource).filter(KnowledgeSource.id == source_id).first()
        if source is not None:
            asyncio.run(process_knowledge_source(db, source))
            reprocessed += 1
    return reprocessed


def main() -> None:
    with SessionLocal() as db:
        reprocessed = reprocess_oversized_sources(db)
        summary = embed_all_pending_chunks(db)
    print(
        "Embedding backfill complete: "
        f"{summary['completed']} completed, {summary['failed']} failed, "
        f"{summary['skipped']} skipped; {reprocessed} oversized sources reprocessed"
    )


if __name__ == "__main__":
    main()
