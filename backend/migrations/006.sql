-- 节点输出按任务隔离。任务的版本和配置不可变。
CREATE TABLE workflow_steps(run_id TEXT REFERENCES runs(id),node TEXT,input_key TEXT,status TEXT,attempt INTEGER,duration_ms INTEGER,output TEXT,PRIMARY KEY(run_id,node));
ALTER TABLE runs ADD COLUMN resumes INTEGER NOT NULL DEFAULT 0;
