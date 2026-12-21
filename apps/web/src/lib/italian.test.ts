import { describe, expect, it } from "vitest";
import { dayBefore, dueSentence, longDate, prepSentence } from "./italian";

describe("date in italiano", () => {
  it("scrive il giorno della settimana senza fuso orario", () => {
    expect(longDate("2026-12-15")).toBe("martedì 15 dicembre 2026");
    expect(longDate("2026-12-16")).toBe("mercoledì 16 dicembre 2026");
    expect(longDate("2027-01-03")).toBe("domenica 3 gennaio 2027");
  });
  it("calcola il giorno prima anche a cavallo di mese e anno", () => {
    expect(dayBefore("2026-12-15")).toBe("2026-12-14");
    expect(dayBefore("2027-01-01")).toBe("2026-12-31");
    expect(dayBefore("2028-03-01")).toBe("2028-02-29");
  });
  it("distingue data da comunicare e nessuna scadenza", () => {
    expect(dueSentence({ kind: "UNKNOWN" })).toBe("data da comunicare");
    expect(dueSentence({ kind: "NONE" })).toBe("nessuna scadenza");
  });
});

describe("ripasso distribuito", () => {
  it("dice quanti giorni restano", () => {
    expect(prepSentence(4)).toBe("ripasso diviso su 4 giorni, oggi compreso");
    expect(prepSentence(1)).toBe("ultimo giorno di ripasso");
    expect(prepSentence(0)).toBe("oggi c'è la verifica: solo un ripasso veloce");
    expect(prepSentence(null)).toBeNull();
  });
});
