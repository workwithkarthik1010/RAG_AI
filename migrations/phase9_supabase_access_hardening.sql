-- Keep application tables accessible through the FastAPI backend only.
-- The backend connects as a role with BYPASSRLS and enforces tenant access.
-- No row data is changed by this migration.

DO $$
DECLARE
    app_table RECORD;
    app_sequence RECORD;
BEGIN
    FOR app_table IN
        SELECT tablename
        FROM pg_tables
        WHERE schemaname = 'public'
          AND left(tablename, 7) = 'rag_ai_'
    LOOP
        EXECUTE format(
            'REVOKE ALL PRIVILEGES ON TABLE public.%I FROM PUBLIC, anon, authenticated',
            app_table.tablename
        );
        EXECUTE format(
            'ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',
            app_table.tablename
        );
    END LOOP;

    FOR app_sequence IN
        SELECT sequence_name
        FROM information_schema.sequences
        WHERE sequence_schema = 'public'
          AND left(sequence_name, 7) = 'rag_ai_'
    LOOP
        EXECUTE format(
            'REVOKE ALL PRIVILEGES ON SEQUENCE public.%I FROM PUBLIC, anon, authenticated',
            app_sequence.sequence_name
        );
    END LOOP;
END;
$$;

ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    REVOKE ALL ON SEQUENCES FROM PUBLIC, anon, authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC, anon, authenticated;
