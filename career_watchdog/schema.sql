CREATE TABLE IF NOT EXISTS sites(
    site_key TEXT PRIMARY KEY, company TEXT NOT NULL, host TEXT UNIQUE NOT NULL,
    blocked INTEGER DEFAULT 0, epoch INTEGER DEFAULT 0, builtin INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS scopes(
    id INTEGER PRIMARY KEY, site_key TEXT REFERENCES sites,
    url TEXT UNIQUE NOT NULL, label TEXT NOT NULL, enabled INTEGER DEFAULT 0,
    baseline INTEGER DEFAULT 0, cursor INTEGER DEFAULT 1, cycle INTEGER DEFAULT 1,
    last_full TEXT, paused_reason TEXT,
    job_limit INTEGER NOT NULL DEFAULT 10 CHECK(job_limit BETWEEN 1 AND 500)
);
CREATE TABLE IF NOT EXISTS adapter_versions(
    site_key TEXT REFERENCES sites, version INTEGER, state TEXT NOT NULL,
    rules TEXT NOT NULL, digest TEXT, report TEXT, created TEXT NOT NULL,
    active INTEGER DEFAULT 0 CHECK(active=0 OR state='verified'),
    PRIMARY KEY(site_key,version)
);
CREATE UNIQUE INDEX IF NOT EXISTS active_adapter ON adapter_versions(site_key) WHERE active=1;
CREATE TABLE IF NOT EXISTS profiles(
    id TEXT PRIMARY KEY, name TEXT NOT NULL, statement TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1, statement_version INTEGER NOT NULL DEFAULT 1,
    active INTEGER NOT NULL DEFAULT 0,
    CHECK(active=0 OR length(trim(statement))>0)
);
CREATE TABLE IF NOT EXISTS batches(
    id INTEGER PRIMARY KEY, started TEXT
);
CREATE TABLE IF NOT EXISTS batch_profiles(
    batch_id INTEGER REFERENCES batches, profile_id TEXT REFERENCES profiles ON DELETE CASCADE,
    profile_version INTEGER NOT NULL, PRIMARY KEY(batch_id,profile_id)
);
CREATE TABLE IF NOT EXISTS runs(
    id INTEGER PRIMARY KEY, batch_id INTEGER REFERENCES batches, scope INTEGER REFERENCES scopes,
    version INTEGER, epoch INTEGER, started TEXT, finished TEXT, status TEXT, pages INTEGER DEFAULT 0,
    total INTEGER, added INTEGER DEFAULT 0, error TEXT,
    collected INTEGER DEFAULT 0, limited INTEGER DEFAULT 0, manual INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS jobs(
    id INTEGER PRIMARY KEY, site_key TEXT REFERENCES sites, external_id TEXT NOT NULL,
    first_run INTEGER REFERENCES runs, first_seen TEXT, last_seen TEXT, stage TEXT,
    revision INTEGER DEFAULT 1, UNIQUE(site_key,external_id)
);
CREATE TABLE IF NOT EXISTS job_versions(
    job_id INTEGER REFERENCES jobs, revision INTEGER, run_id INTEGER REFERENCES runs,
    payload TEXT CHECK(json_valid(payload)), digest TEXT, PRIMARY KEY(job_id,revision)
);
CREATE TABLE IF NOT EXISTS sightings(
    scope INTEGER REFERENCES scopes, job_id INTEGER REFERENCES jobs, cycle INTEGER, missed INTEGER DEFAULT 0,
    PRIMARY KEY(scope,job_id)
);
CREATE TABLE IF NOT EXISTS job_profiles(
    job_id INTEGER NOT NULL REFERENCES jobs ON DELETE CASCADE,
    profile_id TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE,
    relevance INTEGER NOT NULL CHECK(typeof(relevance)='integer' AND relevance BETWEEN 1 AND 100),
    PRIMARY KEY(job_id,profile_id)
);
CREATE INDEX IF NOT EXISTS profile_jobs ON job_profiles(profile_id,relevance DESC,job_id);
CREATE TABLE IF NOT EXISTS wechat_accounts(
    id TEXT PRIMARY KEY, label TEXT NOT NULL UNIQUE, enabled INTEGER NOT NULL DEFAULT 0,
    profile_id TEXT REFERENCES profiles ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS messages(
    account_id TEXT NOT NULL, profile_id TEXT REFERENCES profiles ON DELETE SET NULL,
    id INTEGER PRIMARY KEY, client_id TEXT UNIQUE, body TEXT, status TEXT, created TEXT,
    attempts INTEGER DEFAULT 0, next_attempt TEXT, receipt TEXT, accepted TEXT
);
CREATE TABLE IF NOT EXISTS message_items(
    job_id INTEGER NOT NULL REFERENCES jobs, message_id INTEGER NOT NULL REFERENCES messages,
    part TEXT, account_id TEXT NOT NULL, PRIMARY KEY(job_id,account_id)
);
CREATE TABLE IF NOT EXISTS import_issues(
    run_id INTEGER REFERENCES runs, page INTEGER, error TEXT
);
CREATE INDEX IF NOT EXISTS run_scope ON runs(scope,id);
CREATE INDEX IF NOT EXISTS job_scopes ON sightings(job_id,missed);
CREATE INDEX IF NOT EXISTS jobs_stage ON jobs(stage);
CREATE INDEX IF NOT EXISTS account_queue ON messages(account_id,status,next_attempt);
CREATE INDEX IF NOT EXISTS items_message ON message_items(message_id);
CREATE VIEW IF NOT EXISTS eligible_messages AS
    SELECT m.id FROM messages m JOIN wechat_accounts a ON a.id=m.account_id AND a.enabled
    JOIN profiles p ON p.id=a.profile_id AND p.active AND p.id=m.profile_id
    WHERE EXISTS(SELECT 1 FROM message_items WHERE message_id=m.id)
    AND NOT EXISTS(
        SELECT 1 FROM message_items i JOIN jobs j ON j.id=i.job_id JOIN sites s USING(site_key)
        LEFT JOIN job_profiles x ON x.job_id=j.id AND x.profile_id=m.profile_id
        WHERE i.message_id=m.id AND (s.blocked OR j.stage='suppressed' OR x.profile_id IS NULL)
    );
CREATE TABLE IF NOT EXISTS removed_jobs(
    scope INTEGER NOT NULL REFERENCES scopes ON DELETE CASCADE,
    external_id TEXT NOT NULL, PRIMARY KEY(scope,external_id)
);
CREATE INDEX IF NOT EXISTS incremental_runs ON runs(scope,batch_id DESC) WHERE status='complete' AND added>0;
PRAGMA user_version=5;
