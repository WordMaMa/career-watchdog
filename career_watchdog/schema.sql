CREATE TABLE IF NOT EXISTS sites(
    site_key TEXT PRIMARY KEY, company TEXT NOT NULL, host TEXT UNIQUE NOT NULL,
    blocked INTEGER DEFAULT 0, epoch INTEGER DEFAULT 0, builtin INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS scopes(
    id INTEGER PRIMARY KEY, site_key TEXT REFERENCES sites,
    url TEXT UNIQUE NOT NULL, label TEXT NOT NULL, enabled INTEGER DEFAULT 0,
    baseline INTEGER DEFAULT 0, cursor INTEGER DEFAULT 1, cycle INTEGER DEFAULT 1,
    last_full TEXT, paused_reason TEXT,
    job_limit INTEGER NOT NULL DEFAULT 50 CHECK(job_limit BETWEEN 1 AND 500)
);
CREATE TABLE IF NOT EXISTS adapter_versions(
    site_key TEXT REFERENCES sites, version INTEGER, state TEXT NOT NULL,
    rules TEXT NOT NULL, digest TEXT, report TEXT, created TEXT NOT NULL,
    active INTEGER DEFAULT 0 CHECK(active=0 OR state='verified'),
    PRIMARY KEY(site_key,version)
);
CREATE UNIQUE INDEX IF NOT EXISTS active_adapter ON adapter_versions(site_key) WHERE active=1;
CREATE TABLE IF NOT EXISTS profile_versions(
    id TEXT, version INTEGER, body TEXT, state TEXT, created TEXT, active INTEGER DEFAULT 0,
    PRIMARY KEY(id,version), CHECK(active=0 OR state='confirmed')
);
CREATE UNIQUE INDEX IF NOT EXISTS active_profile_by_id ON profile_versions(id) WHERE active=1;
CREATE TABLE IF NOT EXISTS batches(
    id INTEGER PRIMARY KEY, started TEXT
);
CREATE TABLE IF NOT EXISTS batch_profiles(
    batch_id INTEGER REFERENCES batches, profile_id TEXT, profile_version INTEGER,
    PRIMARY KEY(batch_id,profile_id),
    FOREIGN KEY(profile_id,profile_version) REFERENCES profile_versions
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
CREATE TABLE IF NOT EXISTS matches(
    job_id INTEGER PRIMARY KEY REFERENCES jobs, revision INTEGER,
    batch_id INTEGER REFERENCES batches, result TEXT CHECK(json_valid(result)),
    FOREIGN KEY(job_id,revision) REFERENCES job_versions
);
CREATE TABLE IF NOT EXISTS wechat_accounts(
    id TEXT PRIMARY KEY, label TEXT NOT NULL UNIQUE, enabled INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS messages(
    account_id TEXT NOT NULL,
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
PRAGMA user_version=3;
