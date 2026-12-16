-- Rollback Phase 7. Existing private conversations and chatbot records remain.

DROP TABLE IF EXISTS rag_ai_public_chat_sessions;
DROP TABLE IF EXISTS rag_ai_chatbot_domains;

ALTER TABLE rag_ai_conversations
    DROP CONSTRAINT IF EXISTS ck_rag_ai_conversation_channel;
ALTER TABLE rag_ai_conversations DROP COLUMN IF EXISTS channel;
DROP INDEX IF EXISTS uq_rag_ai_conversations_org_chatbot_id;

DROP INDEX IF EXISTS uq_rag_ai_chatbots_public_id;
ALTER TABLE rag_ai_chatbots DROP COLUMN IF EXISTS published_at;
ALTER TABLE rag_ai_chatbots DROP COLUMN IF EXISTS is_published;
ALTER TABLE rag_ai_chatbots DROP COLUMN IF EXISTS public_id;
