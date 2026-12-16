-- Rollback Phase 3 configuration. Existing chatbot rows and conversations remain.

DROP INDEX IF EXISTS ix_rag_ai_chatbots_active_archived;
DROP INDEX IF EXISTS ix_rag_ai_conversations_is_test;

ALTER TABLE rag_ai_conversations DROP COLUMN IF EXISTS is_test;

ALTER TABLE rag_ai_chatbots
    DROP CONSTRAINT IF EXISTS ck_rag_ai_chatbot_default_language;
ALTER TABLE rag_ai_chatbots
    DROP CONSTRAINT IF EXISTS ck_rag_ai_chatbot_response_length;

ALTER TABLE rag_ai_chatbots DROP COLUMN IF EXISTS archived_at;
ALTER TABLE rag_ai_chatbots DROP COLUMN IF EXISTS is_archived;
ALTER TABLE rag_ai_chatbots DROP COLUMN IF EXISTS response_length;
ALTER TABLE rag_ai_chatbots DROP COLUMN IF EXISTS fallback_message;
ALTER TABLE rag_ai_chatbots DROP COLUMN IF EXISTS welcome_message;
ALTER TABLE rag_ai_chatbots DROP COLUMN IF EXISTS default_language;
ALTER TABLE rag_ai_chatbots DROP COLUMN IF EXISTS tone;
ALTER TABLE rag_ai_chatbots DROP COLUMN IF EXISTS personality;
ALTER TABLE rag_ai_chatbots DROP COLUMN IF EXISTS system_instructions;
ALTER TABLE rag_ai_chatbots DROP COLUMN IF EXISTS business_name;
