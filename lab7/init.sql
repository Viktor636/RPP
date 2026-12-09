-- Этот файл выполняется один раз при первом создании базы данных
-- (Docker кладёт его в папку docker-entrypoint-initdb.d).

-- Раздел IV: таблица для счётчика посещений
CREATE TABLE IF NOT EXISTS counters (
    name  TEXT PRIMARY KEY,
    value BIGINT NOT NULL DEFAULT 0
);

-- Создаём сам счётчик "visits" со значением 0
INSERT INTO counters (name, value) VALUES ('visits', 0)
ON CONFLICT (name) DO NOTHING;

-- Раздел V: таблица запусков периодической задачи
-- slot UNIQUE: на один 10-секундный интервал может быть только одна запись
CREATE TABLE IF NOT EXISTS job_runs (
    id          SERIAL PRIMARY KEY,
    slot        BIGINT NOT NULL UNIQUE,
    instance_id TEXT NOT NULL,
    started_at  TIMESTAMP NOT NULL DEFAULT now()
);
