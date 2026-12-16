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
