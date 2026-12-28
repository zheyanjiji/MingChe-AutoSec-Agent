-- 账户和项目关系。系统角色不自动获得其他项目的读取权。
CREATE TABLE users(id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, password TEXT NOT NULL, role TEXT NOT NULL, disabled INTEGER DEFAULT 0);
CREATE TABLE sessions(token TEXT PRIMARY KEY, uid TEXT REFERENCES users, expires INTEGER NOT NULL);
CREATE TABLE projects(id TEXT PRIMARY KEY, name TEXT NOT NULL, owner TEXT REFERENCES users, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE members(pid TEXT REFERENCES projects, uid TEXT REFERENCES users, role TEXT NOT NULL, PRIMARY KEY(pid,uid));
CREATE TABLE artifacts(pid TEXT REFERENCES projects, digest TEXT, size INTEGER, storage_key TEXT, PRIMARY KEY(pid,digest));
CREATE TABLE revisions(id TEXT PRIMARY KEY, pid TEXT NOT NULL REFERENCES projects, source TEXT, digest TEXT, commit_id TEXT, snapshot TEXT, kept INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX revision_project ON revisions(pid);
CREATE TABLE requests(uid TEXT REFERENCES users,pid TEXT REFERENCES projects,key TEXT,fingerprint TEXT,rid TEXT REFERENCES runs, PRIMARY KEY(uid,pid,key));
CREATE TABLE audit_log(id INTEGER PRIMARY KEY, uid TEXT, action TEXT, target TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
ALTER TABLE runs ADD COLUMN revision_id TEXT REFERENCES revisions;
ALTER TABLE runs ADD COLUMN created_by TEXT REFERENCES users;
ALTER TABLE runs ADD COLUMN config TEXT;
ALTER TABLE runs ADD COLUMN version INTEGER DEFAULT 0;
ALTER TABLE runs ADD COLUMN stop_requested INTEGER DEFAULT 0;
ALTER TABLE runs ADD COLUMN started TEXT;
ALTER TABLE runs ADD COLUMN ended TEXT;
-- 旧记录没有源包，由首次管理员初始化时接管。
INSERT INTO projects(id,name) SELECT 'legacy','历史任务 · 仅清单' WHERE EXISTS(SELECT 1 FROM runs);
INSERT INTO revisions(id,pid,source,snapshot) SELECT id,'legacy','legacy',summary FROM runs;
UPDATE runs SET revision_id=id;
INSERT INTO events(run_id,stage,message) SELECT id,'failed','旧服务中断，升级后请重新创建' FROM runs WHERE status='running';
UPDATE runs SET status='failed',ended=CURRENT_TIMESTAMP,message='旧服务中断，升级后请重新创建' WHERE status='running';
