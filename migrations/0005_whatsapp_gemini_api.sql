-- Allow the direct Gemini API (Carbon Medium) for WhatsApp mooré transcription and translation.
ALTER TABLE wuumtaaba.whatsapp_model_config
    DROP CONSTRAINT IF EXISTS whatsapp_model_config_transcription_check,
    DROP CONSTRAINT IF EXISTS whatsapp_model_config_translation_check;
ALTER TABLE wuumtaaba.whatsapp_model_config
    ADD CONSTRAINT whatsapp_model_config_transcription_check CHECK(transcription IN
        ('antigravity/neon', 'antigravity/carbon-low', 'gemini-api/carbon-medium')),
    ADD CONSTRAINT whatsapp_model_config_translation_check CHECK(translation IN
        ('antigravity/neon', 'antigravity/carbon-low', 'gemini-api/carbon-medium'));
