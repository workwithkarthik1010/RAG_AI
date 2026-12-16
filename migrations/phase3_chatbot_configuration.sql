-- Phase 3 additive migration: chatbot-specific configuration and test conversations.
-- Existing chatbot and conversation records are preserved.

ALTER TABLE rag_ai_chatbots
    ADD COLUMN IF NOT EXISTS business_name VARCHAR(150) NOT NULL DEFAULT '';
ALTER TABLE rag_ai_chatbots
    ADD COLUMN IF NOT EXISTS system_instructions TEXT NOT NULL DEFAULT '';
ALTER TABLE rag_ai_chatbots
    ADD COLUMN IF NOT EXISTS personality VARCHAR(100) NOT NULL DEFAULT 'Helpful';
ALTER TABLE rag_ai_chatbots
    ADD COLUMN IF NOT EXISTS tone VARCHAR(100) NOT NULL DEFAULT 'Friendly and professional';
ALTER TABLE rag_ai_chatbots
    ADD COLUMN IF NOT EXISTS default_language VARCHAR(20) NOT NULL DEFAULT 'English';
ALTER TABLE rag_ai_chatbots
    ADD COLUMN IF NOT EXISTS welcome_message TEXT NOT NULL DEFAULT 'Hello! How can I help you?';
ALTER TABLE rag_ai_chatbots
    ADD COLUMN IF NOT EXISTS fallback_message TEXT NOT NULL DEFAULT 'I do not have enough information to answer that.';
ALTER TABLE rag_ai_chatbots
    ADD COLUMN IF NOT EXISTS response_length VARCHAR(20) NOT NULL DEFAULT 'concise';
ALTER TABLE rag_ai_chatbots
    ADD COLUMN IF NOT EXISTS is_archived BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE rag_ai_chatbots
    ADD COLUMN IF NOT EXISTS archived_at TIMESTAMP NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'ck_rag_ai_chatbot_response_length'
    ) THEN
        ALTER TABLE rag_ai_chatbots
            ADD CONSTRAINT ck_rag_ai_chatbot_response_length
            CHECK (response_length IN ('brief', 'concise', 'detailed'));
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'ck_rag_ai_chatbot_default_language'
    ) THEN
        ALTER TABLE rag_ai_chatbots
            ADD CONSTRAINT ck_rag_ai_chatbot_default_language
            CHECK (default_language IN ('English', 'Telugu', 'Hindi'));
    END IF;
END $$;

ALTER TABLE rag_ai_conversations
    ADD COLUMN IF NOT EXISTS is_test BOOLEAN NOT NULL DEFAULT FALSE;

CREATE INDEX IF NOT EXISTS ix_rag_ai_conversations_is_test
    ON rag_ai_conversations (is_test);
CREATE INDEX IF NOT EXISTS ix_rag_ai_chatbots_active_archived
    ON rag_ai_chatbots (organization_id, is_active, is_archived);
