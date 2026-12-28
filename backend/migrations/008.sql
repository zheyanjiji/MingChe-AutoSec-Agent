-- 补丁与审核结果保持独立，原始快照永不修改。
CREATE TABLE patches(id TEXT PRIMARY KEY,fid TEXT REFERENCES findings,uid TEXT REFERENCES users,origin TEXT,base TEXT,digest TEXT,diff TEXT,applicable INTEGER,regression TEXT,result_digest TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX patch_finding ON patches(fid);
CREATE TABLE decisions(id INTEGER PRIMARY KEY,patch_id TEXT REFERENCES patches,uid TEXT REFERENCES users,decision TEXT,reason TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);
ALTER TABLE runs ADD COLUMN baseline_id TEXT REFERENCES runs;
