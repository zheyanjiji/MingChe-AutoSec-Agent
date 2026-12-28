-- 外部记录绑定具体任务，历史意见只追加。
CREATE TABLE findings(id TEXT PRIMARY KEY,rid TEXT NOT NULL REFERENCES runs,external_key TEXT NOT NULL,record TEXT NOT NULL,version INTEGER DEFAULT 0,created TEXT DEFAULT CURRENT_TIMESTAMP,UNIQUE(rid,external_key));
CREATE TABLE evidence(fid TEXT PRIMARY KEY REFERENCES findings,expected TEXT,observed TEXT,attachment TEXT);
CREATE TABLE reviews(fid TEXT REFERENCES findings,version INTEGER,uid TEXT REFERENCES users,decision TEXT,reason TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(fid,version));
CREATE TABLE review_snapshots(rid TEXT REFERENCES runs,number INTEGER,content TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(rid,number));
