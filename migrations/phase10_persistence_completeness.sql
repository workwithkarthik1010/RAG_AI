-- Additive persistence fields for application records.
-- Existing rows are preserved and receive safe defaults where possible.

ALTER TABLE public.rag_ai_users
    ADD COLUMN IF NOT EXISTS name VARCHAR(150) NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS email VARCHAR(254),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP NOT NULL
        DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC'),
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;

UPDATE public.rag_ai_users
SET name = username
WHERE name IS NULL OR btrim(name) = '';

CREATE UNIQUE INDEX IF NOT EXISTS uq_rag_ai_users_email_ci
    ON public.rag_ai_users (lower(email))
    WHERE email IS NOT NULL AND btrim(email) <> '';

ALTER TABLE public.rag_ai_organizations
    ADD COLUMN IF NOT EXISTS owner_user_id INTEGER;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'fk_rag_ai_organization_owner'
          AND conrelid = 'public.rag_ai_organizations'::regclass
    ) THEN
        ALTER TABLE public.rag_ai_organizations
            ADD CONSTRAINT fk_rag_ai_organization_owner
            FOREIGN KEY (owner_user_id)
            REFERENCES public.rag_ai_users(id)
            ON DELETE SET NULL;
    END IF;
END;
$$;

UPDATE public.rag_ai_organizations AS organization
SET owner_user_id = (
    SELECT membership.user_id
    FROM public.rag_ai_organization_memberships AS membership
    WHERE membership.organization_id = organization.id
      AND membership.role = 'client_admin'
    ORDER BY membership.id
    LIMIT 1
)
WHERE organization.owner_user_id IS NULL;

CREATE INDEX IF NOT EXISTS ix_rag_ai_organizations_owner_user
    ON public.rag_ai_organizations (owner_user_id);

ALTER TABLE public.rag_ai_organization_memberships
    ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'active';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'ck_rag_ai_membership_status'
          AND conrelid = 'public.rag_ai_organization_memberships'::regclass
    ) THEN
        ALTER TABLE public.rag_ai_organization_memberships
            ADD CONSTRAINT ck_rag_ai_membership_status
            CHECK (status IN ('active', 'invited', 'suspended'));
    END IF;
END;
$$;

CREATE INDEX IF NOT EXISTS ix_rag_ai_org_memberships_status
    ON public.rag_ai_organization_memberships (status);

ALTER TABLE public.rag_ai_chatbots
    ADD COLUMN IF NOT EXISTS created_by_user_id INTEGER,
    ADD COLUMN IF NOT EXISTS model_name VARCHAR(150) NOT NULL
        DEFAULT 'openai/gpt-oss-120b',
    ADD COLUMN IF NOT EXISTS appearance_settings JSONB NOT NULL
        DEFAULT '{}'::JSONB;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'fk_rag_ai_chatbot_creator'
          AND conrelid = 'public.rag_ai_chatbots'::regclass
    ) THEN
        ALTER TABLE public.rag_ai_chatbots
            ADD CONSTRAINT fk_rag_ai_chatbot_creator
            FOREIGN KEY (created_by_user_id)
            REFERENCES public.rag_ai_users(id)
            ON DELETE SET NULL;
    END IF;
END;
$$;

CREATE INDEX IF NOT EXISTS ix_rag_ai_chatbots_creator
    ON public.rag_ai_chatbots (created_by_user_id);

ALTER TABLE public.rag_ai_knowledge_sources
    ADD COLUMN IF NOT EXISTS file_content BYTEA;

ALTER TABLE public.rag_ai_knowledge_sources
    DROP CONSTRAINT IF EXISTS ck_knowledge_source_type;

ALTER TABLE public.rag_ai_knowledge_sources
    ADD CONSTRAINT ck_knowledge_source_type
    CHECK (source_type IN ('pdf', 'docx', 'txt', 'csv', 'url', 'manual', 'business_info'));

ALTER TABLE public.rag_ai_conversation_messages
    ADD COLUMN IF NOT EXISTS source_references JSONB NOT NULL DEFAULT '[]'::JSONB;

ALTER TABLE public.rag_ai_public_chat_sessions
    ADD COLUMN IF NOT EXISTS last_activity TIMESTAMP;

UPDATE public.rag_ai_public_chat_sessions
SET last_activity = created_at
WHERE last_activity IS NULL;

ALTER TABLE public.rag_ai_public_chat_sessions
    ALTER COLUMN last_activity SET DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC'),
    ALTER COLUMN last_activity SET NOT NULL;
