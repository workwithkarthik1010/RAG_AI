-- Phase 2 additive migration: organizations, memberships, chatbots,
-- and organization/chatbot ownership for conversations.
-- Existing users, conversations, messages, and chat records are preserved.
CREATE TABLE IF NOT EXISTS rag_ai_organizations (
    id SERIAL PRIMARY KEY,
    name VARCHAR(150) NOT NULL,
    slug VARCHAR(150) NOT NULL UNIQUE,
    description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC'),
    updated_at TIMESTAMP NOT NULL DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')
);
CREATE INDEX IF NOT EXISTS ix_rag_ai_organizations_slug ON rag_ai_organizations (slug);
CREATE INDEX IF NOT EXISTS ix_rag_ai_organizations_is_active ON rag_ai_organizations (is_active);
CREATE TABLE IF NOT EXISTS rag_ai_organization_memberships (
    id SERIAL PRIMARY KEY,
    organization_id INTEGER NULL REFERENCES rag_ai_organizations(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES rag_ai_users(id) ON DELETE CASCADE,
    role VARCHAR(30) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC'),
    updated_at TIMESTAMP NOT NULL DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC'),
    CONSTRAINT ck_rag_ai_org_membership_role CHECK (
        role IN ('super_admin', 'client_admin', 'client_member')
    ),
    CONSTRAINT uq_rag_ai_org_membership_org_user UNIQUE (organization_id, user_id)
);
CREATE INDEX IF NOT EXISTS ix_rag_ai_org_memberships_org ON rag_ai_organization_memberships (organization_id);
CREATE INDEX IF NOT EXISTS ix_rag_ai_org_memberships_user ON rag_ai_organization_memberships (user_id);
CREATE INDEX IF NOT EXISTS ix_rag_ai_org_memberships_role ON rag_ai_organization_memberships (role);
CREATE UNIQUE INDEX IF NOT EXISTS uq_rag_ai_super_admin_user ON rag_ai_organization_memberships (user_id)
WHERE organization_id IS NULL
    AND role = 'super_admin';
CREATE TABLE IF NOT EXISTS rag_ai_chatbots (
    id SERIAL PRIMARY KEY,
    organization_id INTEGER NOT NULL REFERENCES rag_ai_organizations(id) ON DELETE CASCADE,
    name VARCHAR(150) NOT NULL,
    slug VARCHAR(150) NOT NULL UNIQUE,
    description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC'),
    updated_at TIMESTAMP NOT NULL DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')
);
CREATE INDEX IF NOT EXISTS ix_rag_ai_chatbots_organization ON rag_ai_chatbots (organization_id);
CREATE INDEX IF NOT EXISTS ix_rag_ai_chatbots_slug ON rag_ai_chatbots (slug);
ALTER TABLE rag_ai_conversations
ADD COLUMN IF NOT EXISTS organization_id INTEGER NULL;
ALTER TABLE rag_ai_conversations
ADD COLUMN IF NOT EXISTS chatbot_id INTEGER NULL;
DO $$ BEGIN IF NOT EXISTS (
    SELECT 1
    FROM pg_constraint
    WHERE conname = 'fk_rag_ai_conversations_organization'
) THEN
ALTER TABLE rag_ai_conversations
ADD CONSTRAINT fk_rag_ai_conversations_organization FOREIGN KEY (organization_id) REFERENCES rag_ai_organizations(id) ON DELETE
SET NULL;
END IF;
IF NOT EXISTS (
    SELECT 1
    FROM pg_constraint
    WHERE conname = 'fk_rag_ai_conversations_chatbot'
) THEN
ALTER TABLE rag_ai_conversations
ADD CONSTRAINT fk_rag_ai_conversations_chatbot FOREIGN KEY (chatbot_id) REFERENCES rag_ai_chatbots(id) ON DELETE
SET NULL;
END IF;
END $$;
CREATE INDEX IF NOT EXISTS ix_rag_ai_conversations_organization ON rag_ai_conversations (organization_id);
CREATE INDEX IF NOT EXISTS ix_rag_ai_conversations_chatbot ON rag_ai_conversations (chatbot_id);
CREATE INDEX IF NOT EXISTS ix_rag_ai_conversations_org_chatbot ON rag_ai_conversations (organization_id, chatbot_id);