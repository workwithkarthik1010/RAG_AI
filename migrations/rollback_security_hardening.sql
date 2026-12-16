-- Rollback security hardening tables only.

DROP TABLE IF EXISTS rag_ai_rate_limit_counters;
DROP TABLE IF EXISTS rag_ai_revoked_jwt;
