PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS meta(
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users(
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('boss','sales','ops')),
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions(
    token TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users,
    expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS customers(
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
    name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('customer','competitor')),
    owner_id TEXT NOT NULL REFERENCES users, grant_ids TEXT NOT NULL DEFAULT '[]',
    industry TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '', address TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '', preference TEXT NOT NULL DEFAULT '', recent_deal TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS contacts(
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
    customer_id TEXT NOT NULL REFERENCES customers,
    name TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '', position TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS opportunities(
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
    customer_id TEXT NOT NULL REFERENCES customers,
    title TEXT NOT NULL, stage TEXT NOT NULL CHECK(stage IN ('lead','contact','proposal','negotiation','won','lost')),
    amount INTEGER NOT NULL DEFAULT 0 CHECK(amount>=0), next_date TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS followups(
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
    customer_id TEXT NOT NULL REFERENCES customers, opportunity_id TEXT REFERENCES opportunities,
    body TEXT NOT NULL, next_date TEXT NOT NULL DEFAULT '', version_ids TEXT NOT NULL DEFAULT '[]',
    user_id TEXT NOT NULL REFERENCES users
);
CREATE TABLE IF NOT EXISTS contracts(
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
    customer_id TEXT NOT NULL REFERENCES customers, opportunity_id TEXT NOT NULL REFERENCES opportunities,
    title TEXT NOT NULL, number TEXT UNIQUE NOT NULL COLLATE NOCASE, amount INTEGER NOT NULL CHECK(amount>0),
    version_id TEXT NOT NULL REFERENCES versions, notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK(status IN ('draft','pending','approved','rejected','signed')),
    reviewer_id TEXT REFERENCES users, review_comment TEXT NOT NULL DEFAULT '',
    reviewed_at TEXT NOT NULL DEFAULT '', signed_date TEXT NOT NULL DEFAULT '', project_id TEXT REFERENCES projects
);
CREATE TABLE IF NOT EXISTS projects(
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
    customer_id TEXT NOT NULL REFERENCES customers, opportunity_id TEXT NOT NULL REFERENCES opportunities,
    contract_id TEXT NOT NULL UNIQUE REFERENCES contracts, title TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
    due_date TEXT NOT NULL DEFAULT '', status TEXT NOT NULL CHECK(status IN ('active','completed','paused'))
);
CREATE TABLE IF NOT EXISTS entries(
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
    customer_id TEXT NOT NULL REFERENCES customers, project_id TEXT NOT NULL REFERENCES projects,
    kind TEXT NOT NULL CHECK(kind IN ('invoice','payment','refund')), amount INTEGER NOT NULL CHECK(amount>0),
    date TEXT NOT NULL, number TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', version_ids TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS deliveries(
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
    customer_id TEXT NOT NULL REFERENCES customers, project_id TEXT NOT NULL REFERENCES projects,
    title TEXT NOT NULL, to_email TEXT NOT NULL, cc_email TEXT NOT NULL, version_ids TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '', due_date TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK(status IN ('draft','sent','failed','sending')),
    sent_at TEXT NOT NULL DEFAULT '', user_id TEXT NOT NULL REFERENCES users,
    message_id TEXT NOT NULL DEFAULT '', mode TEXT NOT NULL, error TEXT NOT NULL DEFAULT '', eml_sha256 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS documents(
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
    name TEXT NOT NULL, customer_id TEXT NOT NULL REFERENCES customers, opportunity_id TEXT REFERENCES opportunities,
    project_id TEXT REFERENCES projects, owner_id TEXT NOT NULL REFERENCES users,
    latest_version_id TEXT REFERENCES versions
);
CREATE TABLE IF NOT EXISTS versions(
    id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents,
    version INTEGER NOT NULL CHECK(version>0), name TEXT NOT NULL, size INTEGER NOT NULL CHECK(size>0),
    sha256 TEXT NOT NULL, mime TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
    user_id TEXT NOT NULL REFERENCES users, created_at TEXT NOT NULL, UNIQUE(document_id,version)
);
CREATE TABLE IF NOT EXISTS annotations(
    version_id TEXT PRIMARY KEY REFERENCES versions, text TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '', engine TEXT NOT NULL DEFAULT '', keywords TEXT NOT NULL DEFAULT '[]',
    pending INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS shares(
    id TEXT PRIMARY KEY, version_id TEXT NOT NULL REFERENCES versions, sender_id TEXT NOT NULL REFERENCES users,
    user_id TEXT NOT NULL REFERENCES users, message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, read_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS audit(
    seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES users,
    action TEXT NOT NULL, entity TEXT NOT NULL, entity_id TEXT NOT NULL,
    detail TEXT NOT NULL, hash TEXT NOT NULL, prev_hash TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS immutable_audit_update BEFORE UPDATE ON audit
BEGIN SELECT RAISE(ABORT, 'immutable audit'); END;
CREATE TRIGGER IF NOT EXISTS immutable_audit_delete BEFORE DELETE ON audit
BEGIN SELECT RAISE(ABORT, 'immutable audit'); END;
CREATE TRIGGER IF NOT EXISTS immutable_versions_update BEFORE UPDATE ON versions
BEGIN SELECT RAISE(ABORT, 'immutable versions'); END;
CREATE TRIGGER IF NOT EXISTS immutable_versions_delete BEFORE DELETE ON versions
BEGIN SELECT RAISE(ABORT, 'immutable versions'); END;
CREATE TABLE IF NOT EXISTS sync_refs(
    user_id TEXT NOT NULL REFERENCES users, project_id TEXT NOT NULL REFERENCES projects, sync_key TEXT NOT NULL,
    document_id TEXT NOT NULL REFERENCES documents, PRIMARY KEY(user_id,project_id,sync_key)
);
CREATE TABLE IF NOT EXISTS uploads(
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users, project_id TEXT NOT NULL REFERENCES projects,
    sync_key TEXT NOT NULL, name TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL,
    last_version_id TEXT NOT NULL, updated_at INTEGER NOT NULL, UNIQUE(user_id,project_id,sync_key)
);
CREATE INDEX IF NOT EXISTS versions_digest ON versions(sha256);
CREATE INDEX IF NOT EXISTS files_by_customer ON documents(customer_id);
CREATE INDEX IF NOT EXISTS orders_by_customer ON contracts(customer_id);
CREATE INDEX IF NOT EXISTS ledger_by_project ON entries(project_id);

-- Every attachment enters a review queue. A connector never writes the ledger.
CREATE TABLE IF NOT EXISTS intake (
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('upload','demo_dm','demo_group','feishu_dm','feishu_group')),
    owner_id TEXT NOT NULL REFERENCES users, source_name TEXT NOT NULL, identity_hash TEXT NOT NULL,
    message_id TEXT NOT NULL, part TEXT NOT NULL, sent_at INTEGER NOT NULL,
    message_text TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '', content TEXT NOT NULL,
    engine TEXT NOT NULL, name TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL CHECK(size>0),
    locked_project_id TEXT REFERENCES projects, scoped_customer_id TEXT REFERENCES customers,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','archived','dismissed')),
    kind TEXT NOT NULL DEFAULT '' CHECK(kind IN ('','invoice','delivery','other')),
    project_id TEXT REFERENCES projects, entry_id TEXT REFERENCES entries, version_id TEXT REFERENCES versions,
    reviewed_by TEXT REFERENCES users, reason TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>=1),
    UNIQUE(source,identity_hash,message_id,part),
    CHECK ((status='archived')=(version_id IS NOT NULL)),
    CHECK ((status='archived')=(project_id IS NOT NULL)),
    CHECK ((status='pending')=(reviewed_by IS NULL)),
    CHECK (entry_id IS NULL OR (kind='invoice' AND status='archived')),
    CHECK (locked_project_id IS NULL OR project_id IS NULL OR locked_project_id=project_id)
);
CREATE INDEX IF NOT EXISTS intake_conversation ON intake(identity_hash,sent_at);
CREATE INDEX IF NOT EXISTS intake_queue ON intake(status,created_at);
CREATE INDEX IF NOT EXISTS intake_document ON intake(version_id);
CREATE INDEX IF NOT EXISTS intake_entry ON intake(entry_id);
CREATE TABLE IF NOT EXISTS intake_commands (
    identity_hash TEXT NOT NULL, message_id TEXT NOT NULL, intake_id TEXT NOT NULL REFERENCES intake,
    outcome TEXT NOT NULL CHECK(outcome IN ('archived','dismissed')),
    PRIMARY KEY(identity_hash,message_id)
);
CREATE TABLE IF NOT EXISTS intake_notes (
    id TEXT PRIMARY KEY, intake_id TEXT NOT NULL REFERENCES intake,
    created_at TEXT NOT NULL, owner_id TEXT NOT NULL REFERENCES users,
    identity_hash TEXT NOT NULL, message_id TEXT NOT NULL, content TEXT NOT NULL,
    UNIQUE(identity_hash, message_id)
);

-- Additive tables. Existing v1/v2 snapshots keep their original row layouts.
-- Each review records only approved fields. The immutable version is the source.
CREATE TABLE IF NOT EXISTS surveys (
    id TEXT PRIMARY KEY, customer_id TEXT NOT NULL REFERENCES customers,
    version_id TEXT NOT NULL UNIQUE REFERENCES versions, sha256 TEXT NOT NULL,
    user_id TEXT NOT NULL REFERENCES users, created_at TEXT NOT NULL, visited_on TEXT NOT NULL,
    method TEXT NOT NULL, approved TEXT NOT NULL, evidence TEXT NOT NULL,
    UNIQUE(customer_id, sha256)
);
CREATE INDEX IF NOT EXISTS surveys_customer ON surveys(customer_id, created_at);
CREATE TRIGGER IF NOT EXISTS immutable_surveys_update BEFORE UPDATE ON surveys
BEGIN SELECT RAISE(ABORT, 'immutable surveys'); END;
CREATE TRIGGER IF NOT EXISTS immutable_surveys_delete BEFORE DELETE ON surveys
BEGIN SELECT RAISE(ABORT, 'immutable surveys'); END;
CREATE TABLE IF NOT EXISTS classifications (
    id TEXT PRIMARY KEY, customer_id TEXT NOT NULL REFERENCES customers,
    version_id TEXT UNIQUE REFERENCES versions, project_id TEXT UNIQUE REFERENCES projects,
    line TEXT NOT NULL, material TEXT NOT NULL, occurred_on TEXT NOT NULL,
    updated_at TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES users,
    CHECK ((version_id IS NULL) <> (project_id IS NULL)),
    CHECK (project_id IS NULL OR (material='' AND occurred_on=''))
);
-- Only non-confidential public sources may be explicitly shared with the sales team.
CREATE TABLE IF NOT EXISTS resources (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('tender','policy','research','finance')),
    source TEXT NOT NULL, external_id TEXT NOT NULL, title TEXT NOT NULL,
    description TEXT NOT NULL, keywords TEXT NOT NULL, region TEXT NOT NULL,
    published_on TEXT NOT NULL, deadline TEXT NOT NULL, url TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK(visibility IN ('managers','team')),
    filename TEXT NOT NULL DEFAULT '', sha256 TEXT NOT NULL DEFAULT '', size INTEGER NOT NULL DEFAULT 0,
    archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)),
    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
    user_id TEXT NOT NULL REFERENCES users, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    UNIQUE(source,external_id),
    CHECK((filename='' AND size=0 AND sha256='') OR (filename<>'' AND size>0 AND length(sha256)=64))
);
CREATE TABLE IF NOT EXISTS resource_actions (
    id TEXT PRIMARY KEY, customer_id TEXT NOT NULL REFERENCES customers,
    resource_id TEXT NOT NULL REFERENCES resources, revision INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('dismissed','lead')),
    opportunity_id TEXT UNIQUE REFERENCES opportunities, user_id TEXT NOT NULL REFERENCES users,
    updated_at TEXT NOT NULL, UNIQUE(customer_id,resource_id),
    CHECK((status='lead')=(opportunity_id IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS resource_action_source ON resource_actions(resource_id);

-- Additive workflow tables. Keep the column order of v1-v3 backups untouched.
CREATE TABLE IF NOT EXISTS work_tasks (
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    customer_id TEXT NOT NULL REFERENCES customers, opportunity_id TEXT REFERENCES opportunities,
    project_id TEXT REFERENCES projects, owner_id TEXT NOT NULL REFERENCES users,
    created_by TEXT NOT NULL REFERENCES users, title TEXT NOT NULL, due_date TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('follow','milestone','supplement')),
    status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','done','cancelled')),
    note TEXT NOT NULL DEFAULT '', version_ids TEXT NOT NULL DEFAULT '[]',
    closed_by TEXT REFERENCES users, closed_at TEXT NOT NULL DEFAULT '',
    followup_id TEXT UNIQUE REFERENCES followups,
    CHECK((kind='follow')=(project_id IS NULL)),
    CHECK(project_id IS NULL OR opportunity_id IS NULL),
    CHECK((status='open')=(closed_by IS NULL)),
    CHECK((status='open')=(closed_at='')),
    CHECK(kind<>'supplement' OR status<>'cancelled')
);
CREATE INDEX IF NOT EXISTS task_by_customer ON work_tasks(customer_id,status,owner_id);
CREATE INDEX IF NOT EXISTS task_by_project ON work_tasks(project_id,status);
CREATE TABLE IF NOT EXISTS payment_plans (
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    customer_id TEXT NOT NULL REFERENCES customers, project_id TEXT NOT NULL REFERENCES projects,
    title TEXT NOT NULL, due_date TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>0),
    owner_id TEXT NOT NULL REFERENCES users, created_by TEXT NOT NULL REFERENCES users,
    cancelled INTEGER NOT NULL DEFAULT 0 CHECK(cancelled IN (0,1)), reason TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS plans_by_project ON payment_plans(project_id,cancelled,due_date);
CREATE TABLE IF NOT EXISTS entry_allocations (
    id TEXT PRIMARY KEY REFERENCES entries, plan_id TEXT NOT NULL REFERENCES payment_plans
);
CREATE INDEX IF NOT EXISTS allocations_by_plan ON entry_allocations(plan_id);
CREATE TABLE IF NOT EXISTS acceptance_events (
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, project_id TEXT NOT NULL REFERENCES projects,
    customer_id TEXT NOT NULL REFERENCES customers, user_id TEXT NOT NULL REFERENCES users,
    outcome TEXT NOT NULL CHECK(outcome IN ('accepted','returned','reopened')),
    date TEXT NOT NULL, contact TEXT NOT NULL, note TEXT NOT NULL,
    version_id TEXT REFERENCES versions, task_id TEXT UNIQUE REFERENCES work_tasks,
    CHECK((outcome='returned')=(task_id IS NOT NULL)),
    CHECK(outcome<>'accepted' OR version_id IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS acceptance_by_project ON acceptance_events(project_id);
CREATE TABLE IF NOT EXISTS lead_paths (
    id TEXT PRIMARY KEY REFERENCES opportunities, customer_id TEXT NOT NULL REFERENCES customers,
    origin TEXT NOT NULL CHECK(origin IN ('manual','radar','legacy')),
    created_at TEXT NOT NULL, qualified_at TEXT NOT NULL DEFAULT '', qualified_by TEXT REFERENCES users,
    CHECK((qualified_at='')=(qualified_by IS NULL))
);
CREATE TABLE IF NOT EXISTS workflow_requests (
    user_id TEXT NOT NULL REFERENCES users, token TEXT NOT NULL, operation TEXT NOT NULL,
    fingerprint TEXT NOT NULL, result_id TEXT NOT NULL, PRIMARY KEY(user_id,token)
);
