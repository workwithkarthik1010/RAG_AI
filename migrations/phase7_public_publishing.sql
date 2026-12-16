-- Phase 7 additive migration: public chatbot publishing, domains, and sessions.
-- Existing chatbot, conversation, and knowledge records are preserved.

ALTER TABLE rag_ai_chatbots
    ADD COLUMN IF NOT EXISTS public_id VARCHAR(32);
ALTER TABLE rag_ai_chatbots
    ADD COLUMN IF NOT EXISTS is_published BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE rag_ai_chatbots
    ADD COLUMN IF NOT EXISTS published_at TIMESTAMP;

CREATE UNIQUE INDEX IF NOT EXISTS uq_rag_ai_chatbots_public_id
    ON rag_ai_chatbots (public_id)
    WHERE public_id IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_rag_ai_conversations_org_chatbot_id
    ON rag_ai_conversations (organization_id, chatbot_id, id);

ALTER TABLE rag_ai_conversations
    ALTER COLUMN user_id DROP NOT NULL;
ALTER TABLE rag_ai_conversations
    ADD COLUMN IF NOT EXISTS channel VARCHAR(20) NOT NULL DEFAULT 'internal';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'ck_rag_ai_conversation_channel'
    ) THEN
        ALTER TABLE rag_ai_conversations
            ADD CONSTRAINT ck_rag_ai_conversation_channel
            CHECK (channel IN ('internal', 'public_url', 'widget', 'api'));
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS rag_ai_chatbot_domains (
    id SERIAL PRIMARY KEY,
    organization_id INTEGER NOT NULL REFERENCES rag_ai_organizations(id) ON DELETE CASCADE,
    chatbot_id INTEGER NOT NULL,
    domain VARCHAR(253) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC'),
    CONSTRAINT uq_rag_ai_chatbot_domain UNIQUE (chatbot_id, domain),
    CONSTRAINT fk_rag_ai_chatbot_domain_chatbot
        FOREIGN KEY (organization_id, chatbot_id)
        REFERENCES rag_ai_chatbots(organization_id, id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_rag_ai_chatbot_domains_org_chatbot
    ON rag_ai_chatbot_domains (organization_id, chatbot_id);

CREATE TABLE IF NOT EXISTS rag_ai_public_chat_sessions (
    id SERIAL PRIMARY KEY,
    organization_id INTEGER NOT NULL REFERENCES rag_ai_organizations(id) ON DELETE CASCADE,
    chatbot_id INTEGER NOT NULL,
    conversation_id INTEGER NOT NULL,
    session_token_hash VARCHAR(64) NOT NULL UNIQUE,
    channel VARCHAR(20) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    expires_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC'),
    ended_at TIMESTAMP,
    CONSTRAINT ck_rag_ai_public_session_channel
        CHECK (channel IN ('public_url', 'widget', 'api')),
    CONSTRAINT ck_rag_ai_public_session_status
        CHECK (status IN ('active', 'ended')),
    CONSTRAINT fk_rag_ai_public_session_chatbot
        FOREIGN KEY (organization_id, chatbot_id)
        REFERENCES rag_ai_chatbots(organization_id, id)
        ON DELETE CASCADE,
    CONSTRAINT fk_rag_ai_public_session_conversation
        FOREIGN KEY (organization_id, chatbot_id, conversation_id)
        REFERENCES rag_ai_conversations(organization_id, chatbot_id, id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_rag_ai_public_sessions_org_chatbot
    ON rag_ai_public_chat_sessions (organization_id, chatbot_id);
CREATE INDEX IF NOT EXISTS ix_rag_ai_public_sessions_expiry
    ON rag_ai_public_chat_sessions (expires_at);
