# Database migrations directory

`001_initial.sql` creates the PostgreSQL tables, constraints, and indexes for hosts, collection runs, metrics, checks, and alert history.

Apply it only to the intended database after reviewing the target URL:

```bash
psql "$INFRA_MONITOR_DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/001_initial.sql
```
