-- Phase 4 additive migration: private knowledge sources and ordered RAG chunks.
-- Existing records are preserved.

CREATE TABLE IF NOT EXISTS rag_ai_knowledge_sources (
    id SERIAL PRIMARY KEY,
    organization_id INTEGER NOT NULL REFERENCES rag_ai_organizations(id) ON DELETE CASCADE,
    chatbot_id INTEGER NOT NULL REFERENCES rag_ai_chatbots(id) ON DELETE CASCADE,
    source_type VARCHAR(20) NOT NULL,
    source_name VARCHAR(255) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    source_location TEXT,
    storage_path TEXT,
    source_text TEXT,
    mime_type VARCHAR(100),
    file_size INTEGER,
    error_message TEXT,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC'),
    updated_at TIMESTAMP NOT NULL DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC'),
    processed_at TIMESTAMP,
    CONSTRAINT ck_rag_ai_knowledge_source_type
        CHECK (source_type IN ('pdf', 'docx', 'txt', 'url', 'manual', 'business_info')),
    CONSTRAINT ck_rag_ai_knowledge_status
        CHECK (status IN ('pending', 'processing', 'completed', 'failed')),
    CONSTRAINT ck_rag_ai_knowledge_file_size CHECK (file_size IS NULL OR file_size >= 0),
    CONSTRAINT ck_rag_ai_knowledge_chunk_count CHECK (chunk_count >= 0)
);

CREATE INDEX IF NOT EXISTS ix_rag_ai_knowledge_sources_org_chatbot
    ON rag_ai_knowledge_sources (organization_id, chatbot_id);
CREATE INDEX IF NOT EXISTS ix_rag_ai_knowledge_sources_chatbot_status
    ON rag_ai_knowledge_sources (chatbot_id, status);
CREATE INDEX IF NOT EXISTS ix_rag_ai_knowledge_sources_created
    ON rag_ai_knowledge_sources (created_at);

CREATE UNIQUE INDEX IF NOT EXISTS uq_rag_ai_chatbots_org_id
    ON rag_ai_chatbots (organization_id, id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_rag_ai_knowledge_sources_org_chatbot_id
    ON rag_ai_knowledge_sources (organization_id, chatbot_id, id);

CREATE TABLE IF NOT EXISTS rag_ai_knowledge_chunks (
    id SERIAL PRIMARY KEY,
    organization_id INTEGER NOT NULL REFERENCES rag_ai_organizations(id) ON DELETE CASCADE,
    chatbot_id INTEGER NOT NULL REFERENCES rag_ai_chatbots(id) ON DELETE CASCADE,
    knowledge_source_id INTEGER NOT NULL REFERENCES rag_ai_knowledge_sources(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    chunk_text TEXT NOT NULL,
    source_name VARCHAR(255) NOT NULL,
    page_number INTEGER,
    source_location TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC'),
    CONSTRAINT ck_rag_ai_knowledge_chunk_index CHECK (chunk_index >= 0),
    CONSTRAINT ck_rag_ai_knowledge_page_number CHECK (page_number IS NULL OR page_number > 0),
    CONSTRAINT uq_rag_ai_knowledge_chunk_source_index UNIQUE (knowledge_source_id, chunk_index)
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'fk_rag_ai_knowledge_source_chatbot'
    ) THEN
        ALTER TABLE rag_ai_knowledge_sources
            ADD CONSTRAINT fk_rag_ai_knowledge_source_chatbot
            FOREIGN KEY (organization_id, chatbot_id)
            REFERENCES rag_ai_chatbots(organization_id, id)
            ON DELETE CASCADE;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'fk_rag_ai_knowledge_chunk_source'
    ) THEN
        ALTER TABLE rag_ai_knowledge_chunks
            ADD CONSTRAINT fk_rag_ai_knowledge_chunk_source
            FOREIGN KEY (organization_id, chatbot_id, knowledge_source_id)
            REFERENCES rag_ai_knowledge_sources(organization_id, chatbot_id, id)
            ON DELETE CASCADE;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS ix_rag_ai_knowledge_chunks_org_chatbot
    ON rag_ai_knowledge_chunks (organization_id, chatbot_id);
CREATE INDEX IF NOT EXISTS ix_rag_ai_knowledge_chunks_source
    ON rag_ai_knowledge_chunks (knowledge_source_id);
