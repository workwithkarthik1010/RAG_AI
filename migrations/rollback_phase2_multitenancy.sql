-- Rollback for Phase 2. Existing user, chat message, and legacy conversation
-- rows are retained. Organization, membership, chatbot, and new ownership data
-- are intentionally removed only when this rollback is explicitly run.

ALTER TABLE rag_ai_conversations
    DROP CONSTRAINT IF EXISTS fk_rag_ai_conversations_chatbot;
ALTER TABLE rag_ai_conversations
    DROP CONSTRAINT IF EXISTS fk_rag_ai_conversations_organization;

DROP INDEX IF EXISTS ix_rag_ai_conversations_org_chatbot;
DROP INDEX IF EXISTS ix_rag_ai_conversations_chatbot;
DROP INDEX IF EXISTS ix_rag_ai_conversations_organization;

ALTER TABLE rag_ai_conversations DROP COLUMN IF EXISTS chatbot_id;
ALTER TABLE rag_ai_conversations DROP COLUMN IF EXISTS organization_id;

DROP TABLE IF EXISTS rag_ai_chatbots;
DROP TABLE IF EXISTS rag_ai_organization_memberships;
DROP TABLE IF EXISTS rag_ai_organizations;
