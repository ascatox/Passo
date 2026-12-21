-- CR-002 I3.4: messaggi con foto, screenshot e PDF. I file non si conservano: solo tipo, pagine ed esito.
ALTER TABLE ingest.capture_message DROP CONSTRAINT capture_message_text_check;
ALTER TABLE ingest.capture_message
  ADD COLUMN attachments jsonb NOT NULL DEFAULT '[]'::jsonb,
  ADD CONSTRAINT capture_message_text_check CHECK (length(text) <= 4000),
  ADD CONSTRAINT capture_message_not_empty CHECK (length(text) >= 1 OR jsonb_array_length(attachments) >= 1),
  ADD CONSTRAINT capture_message_attachments_max CHECK (jsonb_array_length(attachments) <= 6);
