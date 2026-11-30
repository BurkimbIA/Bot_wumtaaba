CREATE TABLE IF NOT EXISTS wuumtaaba.whatsapp_model_config (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    transcription TEXT NOT NULL DEFAULT 'antigravity/neon'
        CHECK(transcription IN ('antigravity/neon', 'antigravity/carbon-low')),
    translation TEXT NOT NULL DEFAULT 'antigravity/neon'
        CHECK(translation IN ('antigravity/neon', 'antigravity/carbon-low')));
INSERT INTO wuumtaaba.whatsapp_model_config(id) VALUES(1) ON CONFLICT DO NOTHING;
ALTER TABLE wuumtaaba.whatsapp_model_config ENABLE ROW LEVEL SECURITY;
