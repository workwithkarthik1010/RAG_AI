-- Rollback Phase 5. Existing chunk text and metadata remain untouched.

DROP INDEX IF EXISTS ix_rag_ai_knowledge_chunks_embedding_hnsw;
DROP INDEX IF EXISTS ix_rag_ai_knowledge_chunks_org_chatbot_embedding;
DROP INDEX IF EXISTS ix_rag_ai_knowledge_chunks_embedding_status;

ALTER TABLE rag_ai_knowledge_chunks
    DROP CONSTRAINT IF EXISTS ck_rag_ai_knowledge_embedding_status;
ALTER TABLE rag_ai_knowledge_chunks DROP COLUMN IF EXISTS embedding_error;
ALTER TABLE rag_ai_knowledge_chunks DROP COLUMN IF EXISTS embedding_generated_at;
ALTER TABLE rag_ai_knowledge_chunks DROP COLUMN IF EXISTS embedding_status;
ALTER TABLE rag_ai_knowledge_chunks DROP COLUMN IF EXISTS embedding_model;
ALTER TABLE rag_ai_knowledge_chunks DROP COLUMN IF EXISTS embedding;
