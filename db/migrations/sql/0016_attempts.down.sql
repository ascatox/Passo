-- Ritorno alla 0015: si perdono solo i tentativi. Il contatore degli eventi si riallinea a quelli rimasti.
DROP TABLE app.attempt;
UPDATE app.study_session s SET event_count = event_count - d.n
  FROM (SELECT session_id, count(*)::int AS n FROM app.session_event WHERE type = 'ATTEMPT_SAVED' GROUP BY 1) d
 WHERE d.session_id = s.id;
DELETE FROM app.session_event WHERE type = 'ATTEMPT_SAVED';
ALTER TABLE app.session_event DROP CONSTRAINT session_event_type_check;
ALTER TABLE app.session_event ADD CONSTRAINT session_event_type_check CHECK (type IN (
  'PAUSE', 'RESUME', 'HEARTBEAT', 'STEP_DONE', 'HELP_OPENED', 'HELP_CLOSED', 'NOTE_SAVED', 'NOTE_DELETED', 'FINISH'));
