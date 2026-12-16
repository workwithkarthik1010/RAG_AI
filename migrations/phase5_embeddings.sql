-- Phase 5 additive migration: local embeddings and pgvector retrieval.
-- Existing knowledge chunks and metadata are preserved.

CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE rag_ai_knowledge_chunks
    ADD COLUMN IF NOT EXISTS embedding vector(384);
ALTER TABLE rag_ai_knowledge_chunks
    ADD COLUMN IF NOT EXISTS embedding_model VARCHAR(150);
ALTER TABLE rag_ai_knowledge_chunks
    ADD COLUMN IF NOT EXISTS embedding_status VARCHAR(20) NOT NULL DEFAULT 'pending';
ALTER TABLE rag_ai_knowledge_chunks
    ADD COLUMN IF NOT EXISTS embedding_generated_at TIMESTAMP;
ALTER TABLE rag_ai_knowledge_chunks
    ADD COLUMN IF NOT EXISTS embedding_error TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'ck_rag_ai_knowledge_embedding_status'
    ) THEN
        ALTER TABLE rag_ai_knowledge_chunks
            ADD CONSTRAINT ck_rag_ai_knowledge_embedding_status
            CHECK (embedding_status IN ('pending', 'processing', 'completed', 'failed'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS ix_rag_ai_knowledge_chunks_embedding_status
    ON rag_ai_knowledge_chunks (embedding_status);
CREATE INDEX IF NOT EXISTS ix_rag_ai_knowledge_chunks_org_chatbot_embedding
    ON rag_ai_knowledge_chunks (organization_id, chatbot_id, embedding_status);

CREATE INDEX IF NOT EXISTS ix_rag_ai_knowledge_chunks_embedding_hnsw
    ON rag_ai_knowledge_chunks
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64)
    WHERE embedding IS NOT NULL;
