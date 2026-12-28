-- 领取标识防止失去租约的执行器回写结果。
ALTER TABLE runs ADD COLUMN worker TEXT;
ALTER TABLE runs ADD COLUMN lease REAL;
ALTER TABLE runs ADD COLUMN container TEXT;
ALTER TABLE runs ADD COLUMN cleanup INTEGER DEFAULT 0;
CREATE INDEX queue_status ON runs(status,created);
CREATE INDEX revision_runs ON runs(revision_id);
