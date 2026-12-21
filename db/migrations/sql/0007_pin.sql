-- Fase 7a · PIN del dispositivo condiviso (architettura v0.2 §3.12). Il login è dell'adulto: il PIN dello
-- studente apre «Note private» e «Domande». Solo l'hash (scrypt con sale) e il conteggio dei tentativi falliti.
ALTER TABLE app.student_profile
  ADD COLUMN pin_hash         text CHECK (pin_hash IS NULL OR pin_hash LIKE 'scrypt$%'),
  ADD COLUMN pin_failures     int  NOT NULL DEFAULT 0 CHECK (pin_failures >= 0),
  ADD COLUMN pin_locked_until timestamptz;
