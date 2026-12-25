"""Modelli dell'API pubblica /v1 (camelCase) e dell'API interna core<->worker (snake_case)."""

from __future__ import annotations

from datetime import date, datetime, time
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, SecretStr, field_validator, model_validator

from .errors import ApiModel, ErrorCode, StrictModel
from .extraction import Basis, DraftKind, Due, Evidence, ExtractMeta, IssueCode, PageRange

Text80 = Annotated[str, Field(max_length=80)]
Text200 = Annotated[str, Field(max_length=200)]
ExerciseList = Annotated[list[Annotated[str, Field(min_length=1, max_length=40)]], Field(max_length=50)]


class ImportStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    READY = "READY"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class DraftStatus(StrEnum):
    TO_CONFIRM = "TO_CONFIRM"
    CONFIRMED = "CONFIRMED"
    DISCARDED = "DISCARDED"


class DraftOrigin(StrEnum):
    AI = "AI"
    MANUAL = "MANUAL"
    CAPTURE = "CAPTURE"


class Provenance(StrEnum):
    AI = "AI"
    USER = "USER"


class TrialMethod(StrEnum):
    MANUAL = "MANUAL"
    ASSISTED = "ASSISTED"


EDITABLE_FIELDS = ("kind", "subject", "title", "due", "pages", "exercises")
REQUIRED_TO_CONFIRM = ("kind", "subject", "title", "due")


# --- Catalogo -----------------------------------------------------------------


class CatalogItem(ApiModel):
    case_id: str
    label: str
    image_url: str
    transcript_url: str
    pages: int


# --- Bozze --------------------------------------------------------------------


class DraftFields(ApiModel):
    """Campi modificabili. null = non ancora compilato (per due: scelta non fatta)."""

    kind: DraftKind | None = None
    subject: Text80 | None = None
    title: Text200 | None = None
    due: Due | None = None
    pages: PageRange | None = None
    exercises: ExerciseList | None = None


class FieldSource(ApiModel):
    basis: Basis
    evidence: list[Evidence] = Field(default_factory=list)
    inference_note: str | None = None


class DraftView(ApiModel):
    id: UUID
    origin: DraftOrigin
    status: DraftStatus
    deferred: bool
    to_clarify: bool = Field(description="Bozza aperta con data da chiarire, campi mancanti o rinviata")
    missing_fields: list[str]
    version: int
    slot: int | None
    import_id: UUID | None
    trial_id: UUID | None
    source_id: UUID | None = Field(default=None, description="Fonte del documento, per pagine e ritagli (B18)")
    fields: DraftFields
    provenance: dict[str, Provenance]
    sources: dict[str, FieldSource] = Field(description="Base ed evidenze dell'estrazione, solo per bozze AI")
    issues: list[IssueCode]
    commitment_id: UUID | None = None
    updated_at: datetime


class DraftCreate(ApiModel):
    trial_id: UUID | None = None
    fields: DraftFields = Field(default_factory=DraftFields)


class DraftPatch(DraftFields):
    """Solo i campi presenti nel corpo vengono modificati."""


class CommitmentStatus(StrEnum):
    ACTIVE = "ACTIVE"
    MERGED = "MERGED"
    DELETED = "DELETED"


class ActivityVariant(StrEnum):
    """Precisa il tipo: verifica scritta o interrogazione (EXAM), progetto o ricerca (HOMEWORK)."""

    WRITTEN = "WRITTEN"
    ORAL = "ORAL"
    PROJECT = "PROJECT"


class Commitment(ApiModel):
    id: UUID
    draft_id: UUID
    kind: DraftKind
    subject: str
    title: str
    due: Due
    pages: PageRange | None
    exercises: list[str] | None
    created_at: datetime
    status: CommitmentStatus = CommitmentStatus.ACTIVE
    version: int = 1
    profile_id: UUID | None = None
    source_id: UUID | None = None
    source_deleted: bool = Field(default=False, description="La fonte è stata eliminata: l'impegno confermato resta")
    variant: ActivityVariant | None = None
    topic: str | None = None
    estimate_minutes: int | None = None
    notes: str | None = None


Text1000 = Annotated[str, Field(min_length=1, max_length=1000, pattern=r"\S")]
Required80 = Annotated[str, Field(min_length=1, max_length=80, pattern=r"\S")]
Required200 = Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")]
Optional200 = Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")]


class ActivityFields(ApiModel):
    """Inserimento manuale (CR-002 I3.2): materia, tipo, descrizione e scadenza; il resto è facoltativo.
    La scadenza può essere una data, «da comunicare» (UNKNOWN) o «senza scadenza» (NONE)."""

    kind: DraftKind
    variant: ActivityVariant | None = None
    subject: Required80
    title: Required200 = Field(description="Descrizione dell'attività")
    due: Due
    pages: PageRange | None = None
    exercises: ExerciseList | None = None
    topic: Optional200 | None = None
    estimate_minutes: int | None = Field(default=None, ge=5, le=600)
    notes: Text1000 | None = None

    @model_validator(mode="after")
    def _variant(self) -> ActivityFields:
        ok = {None: True, ActivityVariant.WRITTEN: self.kind == DraftKind.EXAM,
              ActivityVariant.ORAL: self.kind == DraftKind.EXAM,
              ActivityVariant.PROJECT: self.kind == DraftKind.HOMEWORK}[self.variant]
        if not ok:
            raise ValueError("variant non compatibile con kind")
        if self.pages is not None and self.pages.to < self.pages.from_:
            raise ValueError("intervallo di pagine invertito")
        return self


class ActivityCreate(ActivityFields):
    allow_duplicate: bool = Field(
        default=False, description="true dopo che lo studente ha confermato di volere una seconda attività uguale")


class ActivityUpdate(ActivityFields):
    """Sostituisce tutti i campi dell'attività (If-Match con la versione letta)."""


class Features(ApiModel):
    """Cosa mostra il client (CR-002): esempi e allegati di prova solo nella demo."""

    demo: bool
    capture: Literal["LIVE", "REPLAY", "OFF"] = Field(
        description="Interpretazione del testo: fornitore reale, replay della demo o spenta (solo inserimento manuale)")
    oral: bool = Field(default=False, description="«Ripeti con Passo» disponibile (CR-004)")


class ConfirmResult(ApiModel):
    draft: DraftView
    commitment: Commitment


# --- Import -------------------------------------------------------------------


class ImportCreate(ApiModel):
    case_id: Annotated[str, Field(min_length=1, max_length=40)]
    trial_id: UUID | None = None


class ImportView(ApiModel):
    id: UUID
    case_id: str
    status: ImportStatus
    error_code: ErrorCode | None = None
    attempts: int
    previous_job_id: UUID | None = None
    preexisting: bool = Field(description="Risultato già esistente restituito a un nuovo import")
    overdue: bool = Field(description="Scadenza complessiva superata senza esito: passare al manuale")
    deadline_at: datetime
    created_at: datetime
    drafts: list[DraftView]


# --- Prove (lab) --------------------------------------------------------------


class TrialCreate(ApiModel):
    case_id: Annotated[str, Field(min_length=1, max_length=40)]
    method: TrialMethod
    order_index: int = Field(ge=1, le=100)


class TrialClose(ApiModel):
    action: Literal["close"]
    duration_active_ms: int = Field(ge=0, le=24 * 3600 * 1000)
    duration_wall_ms: int = Field(ge=0, le=24 * 3600 * 1000)
    transcript_opened: bool = False
    method_switched: bool = False


class TrialSwitch(ApiModel):
    action: Literal["switch_to_manual"]


class TrialSummary(ApiModel):
    confirmed: int
    deferred: int
    discarded: int


class TrialView(ApiModel):
    id: UUID
    case_id: str
    method: TrialMethod
    mode: Literal["REPLAY", "MANUAL", "LIVE"]
    order_index: int
    started_at: datetime
    ended_at: datetime | None
    duration_active_ms: int | None
    duration_wall_ms: int | None
    corrections: int | None
    omissions: int | None
    invented: int | None
    correct_confirmations: int | None
    attempts: int
    cost_eur: float | None
    cost_known: bool
    unit_cost_eur: float | None = Field(description="null = non calcolabile (nessuna conferma corretta o costo ignoto)")
    outcome: str | None
    method_switched: bool
    transcript_opened: bool
    preexisting_result: bool
    exclusion_reason: str | None
    summary: TrialSummary


# --- Identità (B08) -------------------------------------------------------------


class Me(ApiModel):
    household_label: str
    profiles: list[StudentProfile]
    synthetic: bool = Field(False, description="Famiglia di prova: scritta «Simulazione», esempi e materiali "
                                                 "sintetici. Una famiglia vera non li mostra.")


# --- Profilo e disponibilità (B09, RF01) ----------------------------------------


class TextSize(StrEnum):
    NORMAL = "NORMAL"
    LARGE = "LARGE"
    XLARGE = "XLARGE"


Alias = Annotated[str, Field(min_length=1, max_length=40)]


class StudentProfile(ApiModel):
    """Profilo dello studente: pseudonimo e preferenze. Nessun nome reale, nessuna diagnosi."""

    id: UUID
    alias: str
    block_minutes: int
    break_minutes: int
    text_size: TextSize
    show_timer: bool
    show_progress: bool
    version: int
    has_pin: bool = Field(default=False, description="Fase 7a: note private e domande si aprono con il PIN")


class ProfilePatch(ApiModel):
    alias: Alias | None = None
    block_minutes: int | None = Field(default=None, ge=10, le=60)
    break_minutes: int | None = Field(default=None, ge=3, le=20)
    text_size: TextSize | None = None
    show_timer: bool | None = None
    show_progress: bool | None = None


Pin = Annotated[str, Field(pattern=r"^[0-9]{4,6}$", description="Da 4 a 6 cifre")]


class PinChange(ApiModel):
    """Imposta, cambia o toglie (pin nullo) il PIN del profilo. Se c'è già un PIN serve quello attuale."""

    pin: Pin | None
    current_pin: Pin | None = None


class PinUnlock(ApiModel):
    pin: Pin


class PinUnlocked(ApiModel):
    unlocked_until: datetime = Field(description="Note private e domande restano aperte fino a quest'ora")


class PinReset(ApiModel):
    """PIN dimenticato: si toglie il PIN e si cancellano tutte le note private e le domande del profilo."""

    delete_private_notes: Literal[True]


class PinResetResult(ApiModel):
    deleted_notes: int


class AvailabilityKind(StrEnum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"


class AvailabilitySlot(ApiModel):
    """Fascia settimanale (weekday 1 = lunedì … 7 = domenica) oppure eccezione su una data (onDate)."""

    weekday: int | None = Field(default=None, ge=1, le=7)
    on_date: date | None = None
    start: time
    end: time
    kind: AvailabilityKind


class AvailabilityPut(ApiModel):
    slots: list[AvailabilitySlot] = Field(max_length=100)


class AvailabilityView(ApiModel):
    profile_id: UUID
    version: int
    slots: list[AvailabilitySlot]


class TimeInterval(ApiModel):
    start: time
    end: time


class EffectiveAvailability(ApiModel):
    profile_id: UUID
    date: date
    intervals: list[TimeInterval] = Field(description="Tempo disponibile del giorno, già senza le indisponibilità")
    minutes: int


# --- Agenda e conflitti (B10, T09) ----------------------------------------------


class PreparationRule(StrEnum):
    DAY_BEFORE = "DAY_BEFORE"
    CUSTOM = "CUSTOM"


class Preparation(ApiModel):
    """RF03: sessioni per prepararsi a una verifica, distinte dal giorno della verifica."""

    deadline: date
    rule: PreparationRule = Field(description="DAY_BEFORE = ipotesi proposta, modificabile; CUSTOM = scelta utente")
    version: int


class PreparationPatch(ApiModel):
    deadline: date


class ConflictStatus(StrEnum):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"


class ConflictChoice(StrEnum):
    KEEP = "KEEP"
    OTHER = "OTHER"


class ConflictView(ApiModel):
    id: UUID
    commitment_id: UUID = Field(description="Impegno che resta in agenda")
    other_commitment_id: UUID = Field(description="Impegno indicato come lo stesso, non più in agenda")
    field: Literal["due"]
    kept: Due = Field(description="Valore già confermato, valido fino alla rettifica")
    other: Due
    other_source_label: str | None
    status: ConflictStatus
    resolution: ConflictChoice | None
    created_at: datetime
    resolved_at: datetime | None


class AgendaItem(ApiModel):
    commitment: Commitment
    source_label: str | None = Field(description="Etichetta del documento di provenienza, se importato")
    preparation: Preparation | None
    similar: list[UUID] = Field(description="Impegni simili da fonti diverse: mai fusi senza conferma")
    open_conflict: ConflictView | None


class Agenda(ApiModel):
    items: list[AgendaItem] = Field(description="Impegni confermati in agenda, ordinati per scadenza")
    to_clarify: list[DraftView] = Field(description="Bozze aperte con data da chiarire, campi mancanti o rinviate")
    to_confirm: list[DraftView] = Field(description="Altre bozze aperte, non ancora in agenda")


class SameAsRequest(ApiModel):
    other_id: UUID


class SameAsResult(ApiModel):
    kept: AgendaItem
    conflict: ConflictView | None


class DistinctRequest(ApiModel):
    other_id: UUID


class ConflictResolve(ApiModel):
    choice: ConflictChoice


# --- Pianificazione (B11, B12) ---------------------------------------------------


class BlockType(StrEnum):
    WORK = "WORK"
    BREAK = "BREAK"
    MARGIN = "MARGIN"
    PINNED = "PINNED"
    UNAVAILABLE = "UNAVAILABLE"


class BlockState(StrEnum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    DONE = "DONE"
    SKIPPED = "SKIPPED"


class OrderReason(StrEnum):
    EARLIEST_DEADLINE = "EARLIEST_DEADLINE"
    NO_DEADLINE = "NO_DEADLINE"
    USER_ORDER = "USER_ORDER"


class PlanStatus(StrEnum):
    PROPOSED = "PROPOSED"
    ACTIVE = "ACTIVE"
    SUPERSEDED = "SUPERSEDED"
    REJECTED = "REJECTED"


class PlanKind(StrEnum):
    DAY = "DAY"
    REPLAN = "REPLAN"


class PlanOrder(StrEnum):
    AUTO = "AUTO"
    AS_GIVEN = "AS_GIVEN"


class PlanIssueCode(StrEnum):
    DEADLINE_CONFLICT = "DEADLINE_CONFLICT"
    BREAK_NOT_PLACED = "BREAK_NOT_PLACED"
    PINNED_CONFLICT = "PINNED_CONFLICT"
    ACTUAL_OVERLAPS_PINNED = "ACTUAL_OVERLAPS_PINNED"


class PlanChangeType(StrEnum):
    MOVED = "MOVED"
    SHORTENED = "SHORTENED"
    REMOVED = "REMOVED"
    ADDED = "ADDED"
    BREAKS = "BREAKS"
    BREAK_ABSORBED = "BREAK_ABSORBED"
    MARGIN_CONSUMED = "MARGIN_CONSUMED"


Minutes = Annotated[int, Field(ge=5, le=600, multiple_of=5)]


class PlanItemInput(ApiModel):
    commitment_id: UUID
    minutes: Minutes = Field(description="Durata stimata, a passi di 5 minuti")
    splittable: bool = Field(default=True, description="Si può dividere in più blocchi")


class PinnedInput(ApiModel):
    label: Annotated[str, Field(min_length=1, max_length=40)]
    start: time
    end: time


class PlanRequest(ApiModel):
    items: list[PlanItemInput] = Field(min_length=1, max_length=20)
    pinned: list[PinnedInput] = Field(default_factory=list, max_length=10)
    order: PlanOrder = Field(default=PlanOrder.AUTO, description="AUTO = per scadenza; AS_GIVEN = ordine scelto")


class ReplanRequest(ApiModel):
    now: time = Field(description="Ora locale da cui ripianificare")
    recover_skipped: bool = Field(default=False, description="Piano UX I5: ricolloca anche i blocchi saltati")


class BlockProgress(ApiModel):
    state: BlockState
    actual_start: time | None = None
    actual_end: time | None = None


class PlanBlock(ApiModel):
    seq: int
    start: time
    end: time
    minutes: int
    type: BlockType
    commitment_id: UUID | None
    label: str | None
    reason: OrderReason | None
    deadline: date | None
    state: BlockState
    actual_start: time | None
    actual_end: time | None


class PlanIssue(ApiModel):
    code: PlanIssueCode
    commitment_id: UUID | None = None
    label: str | None = None
    minutes: int | None = None
    start: time | None = None
    end: time | None = None


class PlanCarry(ApiModel):
    """Lavoro residuo: minuti che non stanno nel giorno. Mai spostati da soli."""

    commitment_id: UUID
    label: str
    minutes: int
    deadline: date | None
    suggested_day: date | None = Field(description="Primo giorno con tempo libero entro la scadenza, se esiste")


class PlanChange(ApiModel):
    type: PlanChangeType
    commitment_id: UUID | None = None
    label: str | None = None
    before: list[TimeInterval] = Field(default_factory=list)
    after: list[TimeInterval] = Field(default_factory=list)
    minutes: int | None = None


class PlanView(ApiModel):
    id: UUID
    profile_id: UUID
    day: date
    kind: PlanKind
    status: PlanStatus
    version: int
    based_on_id: UUID | None = Field(description="Piano attivo da cui parte la proposta")
    order: PlanOrder
    items: list[PlanItemInput]
    pinned: list[PinnedInput]
    blocks: list[PlanBlock]
    issues: list[PlanIssue]
    carry: list[PlanCarry]
    changes: list[PlanChange] = Field(description="Cosa cambia rispetto al piano attivo")
    margin_minutes: int
    margin_consumed: int
    inputs_hash: str
    created_at: datetime
    decided_at: datetime | None


class PlanPreview(ApiModel):
    """Piano UX I3: il piano che il planner proporrebbe, calcolato senza salvare nulla."""

    profile_id: UUID
    day: date
    items: list[PlanItemInput]
    pinned: list[PinnedInput]
    order: PlanOrder
    blocks: list[PlanBlock]
    issues: list[PlanIssue]
    carry: list[PlanCarry]
    margin_minutes: int
    inputs_hash: str = Field(description="Uguale a quello della proposta creata con gli stessi dati")


class PlanCandidate(ApiModel):
    commitment_id: UUID
    kind: DraftKind
    subject: str
    title: str
    due: Due
    deadline: date | None = Field(description="Entro quando va fatto: preparazione o giorno prima della consegna")
    suggested_minutes: int = Field(description="Minuti proposti per questo giorno (per le verifiche: la quota del "
                                               "ripasso distribuito sui giorni precedenti)")
    preparation_days_left: int | None = Field(
        default=None,
        description="Verifiche: giorni di preparazione che restano, oggi compreso (0 = giorno della prova)")
    version: int = Field(1, description="Versione dell'impegno: una scelta salvata vale solo per questa")


class PlanDay(ApiModel):
    profile_id: UUID
    day: date
    availability: list[TimeInterval]
    unavailable: list[TimeInterval]
    block_minutes: int
    break_minutes: int
    active: PlanView | None
    proposal: PlanView | None
    candidates: list[PlanCandidate]


# --- Studio (Fase 4: B13, B14, B17) ------------------------------------------


class HelpKind(StrEnum):
    """Aiuti senza sequenza obbligata (RF08). HUMAN è sempre disponibile, anche offline."""

    REPHRASE = "REPHRASE"
    HINT = "HINT"
    FORMULA = "FORMULA"
    EXAMPLE = "EXAMPLE"
    HUMAN = "HUMAN"
    AI_HINT = "AI_HINT"  # indizio dal materiale dello studente, con fonte (B16). Richiede la rete


class StudyStep(ApiModel):
    id: str
    title: str
    prompt: str
    helps: dict[HelpKind, str] = Field(description="Aiuti curati del passaggio («Scheda Passo»)")


class ExerciseSummary(ApiModel):
    id: str
    subject: str
    topic: str
    title: str
    steps: int


class Exercise(ApiModel):
    """Esercizio curato. Il risultato e le stringhe vietate restano nel core: il client non li riceve mai."""

    id: str
    subject: str
    topic: str
    title: str
    statement: str = Field(description="Consegna originale, sempre consultabile")
    steps: list[StudyStep]
    content_version: str
    reviewed: bool = Field(description="Rivisto da un tutor. Falso finché la revisione non c'è")
    skill_id: str | None = Field(default=None, description="Abilità principale (CR-003). Nulla: nessuna associazione")


class SkillStatus(StrEnum):
    """Solo fatti, nessuna stima (CR-003 I7): gli esiti arrivano con i tentativi (I8)."""

    TO_TRY = "TO_TRY"  # Da provare
    ATTEMPTED = "ATTEMPTED"  # almeno un tentativo registrato (I8): il dettaglio è nello storico
    OPENED = "OPENED"  # l'esercizio collegato è già stato aperto; nessun giudizio su com'è andata


class SkillRef(ApiModel):
    id: str
    title: str


class NextAction(StrEnum):
    """Azioni del motore di adattamento (CR-003 I9). Le sceglie il core con regole fisse, mai un modello."""

    CLARIFY = "CLARIFY"  # regola 1: risposta da sistemare o dati contraddittori
    INITIAL_CHECK = "INITIAL_CHECK"  # regola 2: due domande brevi, si possono saltare
    FIRST_EXERCISE = "FIRST_EXERCISE"  # regola 2, prova iniziale saltata
    CHANGE_EXPLANATION = "CHANGE_EXPLANATION"  # regola 3: stesso errore confermato in giorni diversi
    ANOTHER_EXAMPLE = "ANOTHER_EXAMPLE"  # regola 4
    HINTS_CLOSED = "HINTS_CLOSED"  # regola 5: variante con indizi chiusi ma disponibili
    ASK_HOW = "ASK_HOW"  # regola 6
    CHALLENGE = "CHALLENGE"  # regola 7: valutata a parte
    CHANGE_CONTEXT = "CHANGE_CONTEXT"  # regola 7 al livello massimo
    BACK_TO_LEVEL = "BACK_TO_LEVEL"  # dopo una sfida non riuscita: il livello raggiunto resta
    ANOTHER_DAY = "ANOTHER_DAY"  # regola 8


class SkillCheck(ApiModel):
    question: int = Field(ge=1)
    total: int
    started: bool


class SkillCheckPut(ApiModel):
    active: bool = Field(description="true: inizia la prova iniziale; false: saltala o chiudila")


class Prerequisite(ApiModel):
    skill: SkillRef
    exercise: ExerciseSummary


class SkillDecision(ApiModel):
    """Prossimo passo proposto. Si ricalcola a ogni lettura dai tentativi: rettificarne uno cambia la proposta."""

    action: NextAction
    rule: int = Field(ge=1, le=8, description="Riga della tabella delle regole (CR-003 §5)")
    reason: str = Field(description="Motivo leggibile, in una frase o due")
    proposed_on: date = Field(description="Giorno proposto: non è una scadenza")
    level: int
    exercise: ExerciseSummary | None
    based_on: list[UUID] = Field(description="Tentativi che spiegano la proposta")
    policy_version: str
    session_id: UUID | None = Field(default=None, description="Prova su cui serve una risposta (regole 1 e 6)")
    explanation: str | None = Field(default=None, description="Un altro modo di vederlo (regola 3)")
    prerequisite: Prerequisite | None = None
    check: SkillCheck | None = None


class Skill(ApiModel):
    id: str = Field(description="Stabile: non cambia se cambiano titolo o descrizione")
    version: int
    subject: str
    title: str
    description: str
    prerequisites: list[SkillRef]
    exercise: ExerciseSummary | None = Field(description="Esercizio che allena questa abilità. Nullo: non c'è ancora, "
                                                         "quindi non si può scegliere come obiettivo")
    reviewed: bool = Field(description="Rivisto da un tutor. Falso: contenuto sperimentale")
    status: SkillStatus
    decision: SkillDecision | None = Field(default=None, description=(
        "Nullo: abilità senza esercizio, oppure migrazione 0017 non ancora applicata"))


class SkillCounts(ApiModel):
    """Conteggi sul primo tentativo valutato di ogni prova. Nessuna percentuale: con pochi dati ingannerebbe."""

    assessed: int
    correct: int
    partial: int
    wrong: int
    autonomy_known: int
    correct_alone: int = Field(description="Corrette da solo, senza strumenti")
    correct_with_tools: int = Field(description="Corrette con i soli strumenti consentiti")
    autonomy_unknown: int
    not_assessed: int = Field(description="Prove con risposta da sistemare")


class SkillAttempt(ApiModel):
    session_id: UUID
    exercise_title: str
    counted: bool = Field(description="È il primo tentativo valutato di una prova ordinaria: entra nei conteggi")
    challenge: bool = Field(default=False, description="Sfida: valutata a parte, mai nei conteggi")
    guided: bool = Field(default=False, description="Fatto insieme, durante un allenamento: mai nei conteggi")
    attempt: AttemptView


class SkillHistory(ApiModel):
    profile_id: UUID
    skill_id: str
    counts: SkillCounts
    attempts: list[SkillAttempt] = Field(description="Dal più recente, al massimo 50")
    trainings: list[TrainingRecord] = Field(default_factory=list, description="Allenamenti scelti o rimandati (I10)")


class LearningGoal(ApiModel):
    skill_id: str
    chosen_at: datetime


class LearningGoalPut(ApiModel):
    skill_id: Annotated[str, Field(min_length=1, max_length=40)]


class LearningView(ApiModel):
    """«Cosa sto imparando»: abilità del catalogo e obiettivo scelto dallo studente."""

    profile_id: UUID
    catalog_version: str
    skills: list[Skill]
    goal: LearningGoal | None


class AiHelpStatus(StrEnum):
    OK = "OK"  # indizio con almeno una citazione verificata
    NO_SOURCE = "NO_SOURCE"  # nessun estratto pertinente: nessuna chiamata al modello
    UNAVAILABLE = "UNAVAILABLE"  # modello in timeout, non raggiungibile o budget esaurito
    INVALID = "INVALID"  # risposta scartata: citazione inesistente, risultato del problema, formato
    SOURCE_DELETED = "SOURCE_DELETED"  # la fonte citata è stata eliminata durante la richiesta


class SessionState(StrEnum):
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"


class SessionEventType(StrEnum):
    PAUSE = "PAUSE"
    RESUME = "RESUME"
    HEARTBEAT = "HEARTBEAT"
    STEP_DONE = "STEP_DONE"
    HELP_OPENED = "HELP_OPENED"
    HELP_CLOSED = "HELP_CLOSED"
    NOTE_SAVED = "NOTE_SAVED"
    NOTE_DELETED = "NOTE_DELETED"
    FINISH = "FINISH"
    ATTEMPT_SAVED = "ATTEMPT_SAVED"  # risposta e come ci si è arrivati (CR-003 I8), anche a sessione conclusa


class PauseReason(StrEnum):
    USER = "USER"  # Pausa
    HIDDEN = "HIDDEN"  # schermo chiuso o app in secondo piano (visibilitychange)
    RECOVERED = "RECOVERED"  # riapertura dopo una chiusura senza pausa: vale l'ultimo segnale ricevuto


class NoteKind(StrEnum):
    PRIVATE = "PRIVATE"
    QUESTION = "QUESTION"


class Outcome(StrEnum):
    CORRECT = "CORRECT"
    PARTIAL = "PARTIAL"
    WRONG = "WRONG"
    NOT_ASSESSED = "NOT_ASSESSED"


class AssessedBy(StrEnum):
    RUBRIC = "RUBRIC"  # confronto con la soluzione curata: verificato
    SELF = "SELF"  # lo dice lo studente (libro, senza soluzione attendibile): mai mescolato ai risultati verificati


class AnswerIssue(StrEnum):
    """Perché una risposta non si può valutare: è da sistemare, non è un errore."""

    NUMBER_UNREADABLE = "NUMBER_UNREADABLE"
    UNIT_MISSING = "UNIT_MISSING"
    UNIT_UNKNOWN = "UNIT_UNKNOWN"
    UNIT_INCOMPATIBLE = "UNIT_INCOMPATIBLE"  # unità di un'altra grandezza


class ErrorKind(StrEnum):
    """Errori riconoscibili dal risultato. È un'ipotesi: conta solo se lo studente la conferma."""

    WRONG_OPERATION = "WRONG_OPERATION"
    INVERTED = "INVERTED"
    FORCES_ADDED = "FORCES_ADDED"
    ONE_FORCE = "ONE_FORCE"
    UNIT_NOT_CONVERTED = "UNIT_NOT_CONVERTED"
    UNIT_MULTIPLE = "UNIT_MULTIPLE"


class Autonomy(StrEnum):
    ALONE = "ALONE"
    ALLOWED_TOOLS = "ALLOWED_TOOLS"  # compatibile con l'autonomia
    WITH_HINT = "WITH_HINT"
    GUIDED = "GUIDED"  # passo passo
    UNKNOWN = "UNKNOWN"


class StudyTool(StrEnum):
    FORMULARY = "FORMULARY"


class OpenedHelp(ApiModel):
    step_id: str
    kind: HelpKind


class AttemptIn(ApiModel):
    """Stato completo del tentativo: un nuovo evento con lo stesso attemptId lo rettifica, non ne aggiunge un altro."""

    attempt_id: UUID
    answer: Annotated[str, Field(max_length=60)] | None = Field(
        default=None, description="Come l'ha scritta lo studente. Solo per gli esercizi con una soluzione curata")
    self_outcome: Literal[Outcome.CORRECT, Outcome.PARTIAL, Outcome.WRONG] | None = Field(
        default=None, description="Autovalutazione, solo per il percorso sul libro")
    autonomy: Autonomy | None = Field(default=None, description="Dichiarata dallo studente. Assente: sconosciuta")
    tools: list[StudyTool] = Field(default_factory=list, max_length=5)
    used_helps: list[OpenedHelp] = Field(default_factory=list, max_length=60, description=(
        "Aiuti che lo studente dice di aver usato, tra quelli aperti. Aprire un aiuto non basta per finire qui"))
    helped_by_person: bool = Field(default=False, description="Una persona ha aiutato sulla soluzione. Ricordare di "
                                                              "iniziare è un'altra cosa e non si registra qui")
    time_zone: Annotated[str, Field(max_length=60)] | None = Field(default=None, description="Fuso IANA")
    step_id: Annotated[str, Field(max_length=40)] | None = Field(
        default=None, description="Solo negli allenamenti: la fase a cui si riferisce la risposta")
    error_confirmed: bool | None = Field(default=None, description="Lo studente conferma o esclude l'errore ipotizzato")


class AttemptView(ApiModel):
    id: UUID
    ordinal: int = Field(description="Nella sessione, da 1. Per i conteggi vale il primo tentativo valutato")
    at: datetime
    time_zone: str
    local_date: date
    content_version: str
    answer: str | None
    outcome: Outcome
    assessed_by: AssessedBy | None
    issue: AnswerIssue | None
    autonomy: Autonomy
    error_kind: ErrorKind | None = Field(default=None, description="Errore ipotizzato dal risultato")
    error_text: str | None = Field(default=None, description="Lo stesso, da chiedere allo studente")
    error_confirmed: bool | None = None
    to_clarify: bool = Field(description="Dati contraddittori («da solo» con un aiuto usato): autonomia sconosciuta")
    tools: list[StudyTool]
    used_helps: list[OpenedHelp]
    helped_by_person: bool
    revisions: int = Field(description="Quante volte la risposta è stata riscritta. Le versioni restano negli eventi")
    step_id: str | None = Field(default=None, description="Allenamento: fase della risposta")


class SessionEventIn(ApiModel):
    event_id: UUID = Field(description="Generato dal client: il server deduplica per questo id")
    seq: int = Field(ge=0, description="Contatore del client nella sessione, per ordinare eventi con la stessa ora")
    type: SessionEventType
    at: datetime = Field(description="Quando è successo sul dispositivo (con fuso)")
    step_id: Annotated[str, Field(max_length=40)] | None = None
    kind: HelpKind | None = None
    reason: PauseReason | None = None
    note_id: UUID | None = None
    note_kind: NoteKind | None = None
    body: Annotated[str, Field(max_length=1000)] | None = None
    source_ids: list[UUID] | None = Field(default=None, max_length=3,
                                          description="Nota derivata da un indizio: fonti citate (B19)")
    attempt: AttemptIn | None = None


class SessionEventsIn(ApiModel):
    events: list[SessionEventIn] = Field(min_length=1, max_length=500)


# --- Allenamento 3-8-4 (CR-003 I10) --------------------------------------------


class TrainingStatus(StrEnum):
    NONE = "NONE"  # niente da proporre oggi, o migrazione 0018 non ancora applicata
    PROPOSED = "PROPOSED"
    POSTPONED = "POSTPONED"  # «Più tardi»: non si ripropone da solo, ma si può ancora iniziare
    NO_TIME = "NO_TIME"  # la giornata non ha spazio: si suggerisce un altro giorno
    STARTED = "STARTED"
    DONE = "DONE"


class TrainingPlace(ApiModel):
    """Dove sta l'allenamento. Con un blocco ne usa una parte, il resto è per il compito. Il piano non si scrive mai."""

    start: time
    end: time
    plan_id: UUID | None = Field(default=None, description="Nullo: tempo libero nella disponibilità di oggi")
    block_seq: int | None = None
    block_label: str | None = None
    left_minutes: int = Field(description="Minuti del blocco che restano al compito")


class TrainingOffer(ApiModel):
    day: date
    status: TrainingStatus
    skill: SkillRef | None = None
    subject: str | None = None
    minutes: int = 0
    exercise_id: str | None = Field(default=None, description="Prova finale: identifica la proposta quando si inizia")
    action: NextAction | None = None
    rule: int | None = None
    reason: str | None = None
    based_on: list[UUID] = Field(default_factory=list)
    policy_version: str | None = None
    place: TrainingPlace | None = None
    suggested_day: date | None = Field(default=None, description="NO_TIME: primo giorno con tempo libero")
    session_id: UUID | None = None
    used_minutes: int = Field(default=0, description="Tempo attivo dell'allenamento di oggi, senza le pause")


class TrainingStart(ApiModel):
    exercise_id: Annotated[str, Field(max_length=40)] = Field(description="Quello della proposta mostrata")
    now: time | None = Field(default=None, description="Ora locale, per il tempo libero che resta")


class TrainingPut(ApiModel):
    status: Literal[TrainingStatus.POSTPONED]
    now: time | None = None


class TrainingRecord(ApiModel):
    """Perché quel giorno è stato proposto quell'allenamento. Copia fissata alla scelta: le regole possono cambiare."""

    day: date
    status: TrainingStatus
    reason: str
    rule: int
    policy_version: str
    based_on: list[UUID]
    minutes: int
    exercise_title: str
    session_id: UUID | None


class TrainingPhase(ApiModel):
    step_id: str
    minutes: int = Field(description="Durata indicativa: si va avanti quando si vuole")
    statement: str
    question: str | None = Field(default=None, description="Domanda guida")
    worked: list[str] = Field(default_factory=list, description="Esempio svolto. Fuori da ogni conteggio")


class TrainingView(ApiModel):
    skill: SkillRef
    reason: str
    minutes: int
    phases: list[TrainingPhase]
    exercise: Exercise = Field(description="Le tre fasi come passaggi, con gli aiuti: basta per lavorare senza rete")
    explanation: str | None = Field(default=None, description="Un altro modo di vederlo (regola 3)")
    place: TrainingPlace


class SessionStart(ApiModel):
    profile_id: UUID
    exercise_id: Annotated[str, Field(max_length=40)] | None = Field(
        default=None, description="Esercizio del catalogo. Assente: percorso sul libro dal blocco del piano (I4)")
    plan_id: UUID | None = Field(default=None, description="Piano attivo da cui parte la sessione (Inizia in Oggi)")
    block_seq: int | None = None
    local_time: time | None = Field(default=None, description="Ora locale di inizio, per il blocco del piano")


class SessionNote(ApiModel):
    id: UUID
    kind: NoteKind
    body: str
    updated_at: datetime
    source_ids: list[UUID] = Field(default_factory=list, description="Fonti da cui deriva: si elimina con loro")


class AiHelpRef(ApiModel):
    """Indizio con fonte già chiesto: solo riferimenti, il testo si rilegge dal server (mai in cache)."""

    request_id: UUID
    step_id: str
    status: AiHelpStatus


class SessionView(ApiModel):
    id: UUID
    profile_id: UUID
    exercise_id: str
    book: Exercise | None = Field(default=None, description="Percorso sul libro (I4): passaggi dai dati confermati, "
                                                            "senza aiuti curati")
    training: TrainingView | None = Field(default=None, description="Allenamento 3-8-4 (CR-003 I10)")
    plan_id: UUID | None
    block_seq: int | None
    block_label: str | None
    state: SessionState
    current_step_id: str | None = Field(description="Passaggio su cui riprendere; nullo a sessione conclusa")
    steps_done: list[str]
    opened_helps: list[OpenedHelp] = Field(description="Aiuti già aperti, in ordine")
    visible_help: OpenedHelp | None = Field(description="Aiuto aperto al momento della pausa: si riapre con Riprendi")
    notes: list[SessionNote]
    active_minutes: int = Field(description="Tempo attivo, senza il tempo a schermo chiuso (RN02). Non mostrato "
                                            "durante lo studio")
    active_seconds: int = Field(default=0, description="Lo stesso, per il timer facoltativo dell'allenamento")
    started_at: datetime
    last_event_at: datetime
    completed_at: datetime | None
    events: int
    source_ids: list[UUID] = Field(default_factory=list, description="Materiali scelti per la sessione (RF14)")
    ai_helps: list[AiHelpRef] = Field(default_factory=list)
    attempts: list[AttemptView] | None = Field(default=None, description="null: il server non può ancora salvarli "
                                                                        "(manca la 0016), il client non li chiede")
    revision: int = Field(default=0, description="Cresce quando il server toglie dati derivati da una fonte "
                                                 "eliminata: il client scarta la copia in cache")


class SessionEventsResult(ApiModel):
    accepted: int
    duplicates: int
    ignored: int = Field(description="Eventi registrati ma senza effetto (es. passaggio già fatto)")
    rejected: int = Field(default=0, description="Eventi scartati perché citano una fonte eliminata (B19)")
    diverged: int = Field(default=0, description="Tentativi con un eventId già ricevuto ma contenuto diverso: resta il "
                                                 "primo, il client rilegge la sessione e chiede allo studente")
    session: SessionView


class SummaryAudience(StrEnum):
    FAMILY = "FAMILY"
    TUTOR = "TUTOR"


class SummaryItemKind(StrEnum):
    DONE = "DONE"
    REMAINING = "REMAINING"
    HELPS = "HELPS"
    TIME = "TIME"
    RESULT = "RESULT"
    QUESTION = "QUESTION"
    PRIVATE_NOTE = "PRIVATE_NOTE"


class SummaryItem(ApiModel):
    id: str = Field(description="done, remaining, helps, time, result oppure note:<id>")
    kind: SummaryItemKind
    label: str
    text: str
    default_for: list[SummaryAudience] = Field(description="Selezionato all'inizio per questi destinatari")


class SummaryRequest(ApiModel):
    audience: SummaryAudience
    include: list[Annotated[str, Field(max_length=60)]] = Field(max_length=50)


class SummaryView(ApiModel):
    """Anteprima da mostrare sul dispositivo. Nessun invio automatico (RF10)."""

    id: UUID
    session_id: UUID
    audience: SummaryAudience
    title: str
    items: list[SummaryItem]
    created_at: datetime


# --- Fonti (Fase 5: B15, B16, B19) --------------------------------------------


class SourceStatus(StrEnum):
    PENDING_UPLOAD = "PENDING_UPLOAD"
    READY = "READY"
    REJECTED = "REJECTED"


class SourceOrigin(StrEnum):
    CATALOG = "CATALOG"  # creata da un import del catalogo
    UPLOAD = "UPLOAD"  # caricata e verificata


class TextOrigin(StrEnum):
    DOCUMENT_TEXT = "DOCUMENT_TEXT"  # strato di testo del PDF
    OCR = "OCR"  # non disponibile (B18b rinviato)
    NONE = "NONE"  # immagine senza testo: non si può cercare né citare


class SourceMime(StrEnum):
    PNG = "image/png"
    JPEG = "image/jpeg"
    PDF = "application/pdf"


class MaterialItem(ApiModel):
    """Materiale sintetico del catalogo chiuso, scaricabile per provare il caricamento."""

    material_id: str
    label: str
    subject: str | None
    mime: SourceMime
    pages: int
    size: int
    file_url: str


class SourcePage(ApiModel):
    page_number: int = Field(description="Posizione nel file, da 1. Diversa dal numero stampato")
    printed_number: int | None = Field(description="Numero stampato sulla pagina, se noto")
    text_origin: TextOrigin


class SourceView(ApiModel):
    id: UUID
    origin: SourceOrigin
    status: SourceStatus
    label: str
    subject: str | None
    mime: SourceMime
    page_count: int
    pages: list[SourcePage]
    reject_code: ErrorCode | None = None
    created_at: datetime
    ready_at: datetime | None
    real: bool = Field(default=False, description="Documento vero (Fase 7b), non del catalogo sintetico")
    expires_at: datetime | None = Field(default=None, description="Documento vero: quando si cancella da solo")


class UploadRequest(ApiModel):
    mime: Annotated[str, Field(max_length=100)]
    size: int = Field(ge=1, description="Byte dichiarati. Il server li ricontrolla sull'oggetto")
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    label: Annotated[str, Field(min_length=1, max_length=80)] | None = Field(
        default=None, description="Nome mostrato per un documento vero; ignorato per il catalogo sintetico")


class UploadTicket(ApiModel):
    source: SourceView
    upload_url: str | None = Field(description="PUT dei byte, firmato e breve. Nullo se il file è già una fonte")
    expires_at: datetime | None


class PageLink(ApiModel):
    url: str = Field(description="URL firmato, valido 60 s. Dopo l'eliminazione della fonte risponde 404")
    expires_at: datetime
    mime: SourceMime
    page_number: int
    printed_number: int | None
    text_origin: TextOrigin
    text: str | None = Field(description="Testo della pagina, se il file ne ha uno")


class DeletionImpact(ApiModel):
    """Cosa sparisce e cosa resta eliminando una fonte (RF11), prima di confermare."""

    source_id: UUID
    label: str
    pages: int
    excerpts: int
    drafts_removed: int
    commitments_kept: int = Field(description="Impegni già confermati: restano con la nota «fonte eliminata»")
    imports_cancelled: int
    hints_removed: int
    notes_removed: int = Field(description="Note salvate da un indizio di questa fonte")
    summaries_removed: int
    sessions_unlinked: int
    formulary_entries_removed: int = 0
    oral_quotes_removed: int = Field(default=0, description="Punti di «Ripeti con Passo» che citavano questa fonte")


# --- Documenti veri con consenso (Fase 7b, decisione D6) ------------------------------

DOCUMENTS_NOTICE_VERSION = "2026-12-22.1"
DOCUMENTS_RETENTION_DAYS = 30


class DocumentsStatus(StrEnum):
    OFF = "OFF"
    ON = "ON"


class DocumentsConsentView(ApiModel):
    """Interruttore della famiglia: spento finché un adulto non dà il consenso registrato."""

    status: DocumentsStatus
    notice_version: str = Field(description="Versione della nota informativa in vigore")
    retention_days: int
    granted_at: datetime | None
    real_sources: int = Field(description="Documenti veri conservati adesso")
    ai_live: bool = Field(description="Se vero, foto e PDF partono verso il modello (OpenRouter, ZDR)")


class DocumentsConsentGrant(ApiModel):
    """Consenso dell'adulto. Serve un accesso con password negli ultimi 10 minuti."""

    notice_version: str
    accept_send: Literal[True] = Field(description="Le foto e i PDF partono verso il modello per essere letti")
    accept_store: Literal[True] = Field(description="I documenti restano su Passo fino alla cancellazione automatica")


class DocumentsRevokeResult(ApiModel):
    sources_deleted: int


class HouseholdErase(ApiModel):
    confirm: Literal["ELIMINA"] = Field(description="Parola scritta dall'adulto per confermare")


class HouseholdEraseResult(ApiModel):
    rows_deleted: int
    sources_deleted: int


# --- Famiglia vera (uscita dalla simulazione) -----------------------------------------------


class HouseholdCreate(ApiModel):
    """Prima famiglia di un adulto invitato: nome della famiglia e pseudonimo dello studente (RF01: niente nomi
    reali obbligatori, nessuna diagnosi). Nessun dato di esempio."""

    household_label: Annotated[str, Field(min_length=1, max_length=60, pattern=r"\S")]
    student_alias: Annotated[str, Field(min_length=1, max_length=40, pattern=r"\S")]


class SessionSourcesPut(ApiModel):
    source_ids: list[UUID] = Field(max_length=10)


class SearchHit(ApiModel):
    source_id: UUID
    source_label: str
    page_number: int
    printed_number: int | None
    text: str


class SearchResult(ApiModel):
    query: str
    searched_sources: int
    hits: list[SearchHit]


class HelpRequest(ApiModel):
    request_id: UUID = Field(description="Generato dal client: ripetere la richiesta non chiama di nuovo il modello")
    step_id: Annotated[str, Field(max_length=40)]


class Citation(ApiModel):
    source_id: UUID
    source_label: str
    page_number: int
    printed_number: int | None
    quote: str


class MissingReason(StrEnum):
    NO_SOURCE_SELECTED = "NO_SOURCE_SELECTED"  # nessun materiale scelto per la sessione
    TEXT_NOT_AVAILABLE = "TEXT_NOT_AVAILABLE"  # solo immagini senza testo (nessun OCR)
    PAGES_NOT_UPLOADED = "PAGES_NOT_UPLOADED"  # pagine citate dal compito e non caricate
    NO_RELEVANT_EXCERPT = "NO_RELEVANT_EXCERPT"  # testo presente ma niente di pertinente al passaggio


class PrintedRange(ApiModel):
    from_: int = Field(alias="from")
    to: int


class MissingItem(ApiModel):
    reason: MissingReason
    printed_pages: PrintedRange | None = None


class AiHelp(ApiModel):
    status: AiHelpStatus
    text: str | None = None
    citations: list[Citation] = Field(default_factory=list)
    missing: list[MissingItem] = Field(default_factory=list)


class CuratedHelp(ApiModel):
    kind: HelpKind
    text: str
    provenance: Literal["PASSO_CURATED"] = "PASSO_CURATED"
    label: str = "Scheda Passo, non dal tuo libro"


class HelpAction(StrEnum):
    UPLOAD_PAGE = "UPLOAD_PAGE"
    SHOW_CURATED = "SHOW_CURATED"
    ASK_TUTOR = "ASK_TUTOR"
    RETRY = "RETRY"


class HelpResponse(ApiModel):
    request_id: UUID
    step_id: str
    curated: CuratedHelp = Field(description="Sempre presente e distinto dall'indizio con fonte")
    ai: AiHelp
    actions: list[HelpAction]
    created_at: datetime


# --- Formulario generato in bozza (B20, RF14, T06) ------------------------------


class FormularyStatus(StrEnum):
    READY = "READY"  # voci proposte, ciascuna con citazione verificata (anche zero se nessuna reggeva)
    NO_SOURCE = "NO_SOURCE"  # nessun estratto pertinente tra i materiali scelti: nessuna chiamata al modello
    UNAVAILABLE = "UNAVAILABLE"  # modello in timeout, non raggiungibile o tetto di spesa raggiunto
    INVALID = "INVALID"  # risposta inutilizzabile
    SOURCE_DELETED = "SOURCE_DELETED"  # le fonti citate sono state eliminate durante la richiesta


class FormularyEntryStatus(StrEnum):
    PROPOSED = "PROPOSED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class FormularySymbolView(ApiModel):
    symbol: Annotated[str, Field(min_length=1, max_length=12)]
    meaning: Annotated[str, Field(min_length=1, max_length=80)]
    unit: Annotated[str, Field(max_length=20)] = ""


class FormularyEntry(ApiModel):
    id: UUID
    name: str
    formula: str
    symbols: list[FormularySymbolView]
    citation: Citation = Field(description="Pagina apribile da cui viene la formula")
    status: FormularyEntryStatus
    edited: bool = Field(description="Corretta dallo studente: il testo non è più quello del modello")
    version: int


class FormularyView(ApiModel):
    id: UUID
    session_id: UUID
    request_id: UUID
    status: FormularyStatus
    entries: list[FormularyEntry]
    missing: list[MissingItem] = Field(default_factory=list)
    dropped: int = Field(description="Voci proposte dal modello e scartate dai controlli")
    created_at: datetime


class FormularyAsk(ApiModel):
    request_id: UUID = Field(description="Generato dal client: ripetere la richiesta non chiama di nuovo il modello")


class FormularyEntryPatch(ApiModel):
    """Rettifica e approvazione di una voce. Name, formula e simboli modificati segnano la voce come corretta."""

    name: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    formula: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    symbols: list[FormularySymbolView] | None = Field(default=None, max_length=8)
    status: FormularyEntryStatus | None = None


# --- API interna core <-> worker (S1-01) --------------------------------------


class SourcePayload(StrictModel):
    mime: Literal["image/png"]
    received_on: str
    page_count: int
    content_b64: str


class CompleteRequest(StrictModel):
    attempt: int = Field(ge=1)
    token: UUID
    outcome: Literal["OK", "TIMEOUT", "INVALID_RESPONSE", "BUDGET_EXCEEDED", "AI_UNAVAILABLE"]
    envelope: dict | None = Field(default=None, description="Risultato grezzo dell'AI, rivalidato dal core")
    meta: ExtractMeta | None = None


class CompleteResponse(StrictModel):
    status: ImportStatus
    retry: bool
    retry_in_s: int | None = None


# --- Acquisizione in linguaggio naturale (CR-001) ---------------------------------


class CaptureState(StrEnum):
    REVIEW = "REVIEW"
    APPLIED = "APPLIED"
    CANCELLED = "CANCELLED"
    NOTE = "NOTE"


class CaptureAction(StrEnum):
    CREATE = "CREATE"
    COMPLETE = "COMPLETE"
    MOVE = "MOVE"
    LINK = "LINK"


class CaptureItemState(StrEnum):
    READY = "READY"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    QUESTION = "QUESTION"
    DUPLICATE = "DUPLICATE"


class CaptureTarget(ApiModel):
    """Bozza da completare o impegno da spostare, con i valori di prima per il confronto prima/dopo."""

    type: Literal["DRAFT", "COMMITMENT"]
    id: UUID
    version: int
    kind: DraftKind | None = None
    subject: str | None = None
    title: str | None = None
    due: Due | None = None
    pages: PageRange | None = Field(default=None, description="LINK: pagine già indicate sulla verifica, prima")


class CaptureItem(ApiModel):
    id: str
    action: CaptureAction
    state: CaptureItemState
    kind: DraftKind | None = None
    oral: bool | None = None
    subject: str | None = None
    title: str | None = None
    due: Due | None = Field(default=None, description="null = scadenza non indicata")
    pages: PageRange | None = None
    exercises: list[str] | None = None
    reasons: list[str] = Field(default_factory=list, description="Perché la riga è da chiarire (codici)")
    provenance: dict[str, Literal["INPUT", "INFERENCE", "USER"]] = Field(default_factory=dict)
    quote: str | None = Field(default=None, description="Frammento del messaggio da cui viene la riga")
    message_seq: int | None = None
    target: CaptureTarget | None = None
    duplicate_of: str | None = Field(default=None, description="Descrizione dell'impegno già presente")
    selected: bool = Field(description="Selezione predefinita: le nuove pronte sì, gli spostamenti no")


class CaptureChoice(ApiModel):
    id: str
    label: str
    detail: str | None = None


class CaptureQuestion(ApiModel):
    id: str
    item_id: str | None = None
    kind: Literal["MOVE_TARGET", "MOVE_CREATE", "CORRECTION_TARGET", "COMPLETE_TARGET", "PAST_DATE",
                  "DATE_MISMATCH", "SIMILAR", "LINK_TARGET",
                  "DATE_CONFLICT"]
    text: str
    choices: list[CaptureChoice]


class CaptureAttachmentInfo(ApiModel):
    """Solo cosa è stato allegato e se si è letto: i file non vengono conservati (CR-002 I3.4)."""

    kind: Literal["IMAGE", "PDF"]
    pages: int | None = None
    status: Literal["SENT", "READ", "UNREADABLE", "REJECTED"] = Field(
        description="SENT inviato, READ letto, UNREADABLE illeggibile per il fornitore, REJECTED scartato dal core")
    error_code: ErrorCode | None = None


class CaptureMessage(ApiModel):
    seq: int
    text: str = Field(description="Vuoto se il messaggio è fatto solo di allegati")
    sent_at: datetime
    status: Literal["PENDING", "DONE", "UNHANDLED", "FAILED", "SUPERSEDED"]
    error_code: ErrorCode | None = None
    attachments: list[CaptureAttachmentInfo] = Field(default_factory=list)


class CaptureOutcome(ApiModel):
    created: int
    completed: int
    moved: int
    linked: int = Field(default=0, description="Verifiche a cui sono state collegate pagine di studio")
    duplicates: int
    deferred: int
    commitment_ids: list[UUID]


class CaptureView(ApiModel):
    id: UUID
    state: CaptureState
    revision: int
    reference_at: datetime
    items: list[CaptureItem]
    question: CaptureQuestion | None = Field(description="Una sola domanda per volta")
    questions_left: int = Field(description="Altre domande in attesa dopo quella mostrata")
    notices: list[str]
    messages: list[CaptureMessage]
    selected_ids: list[str]
    outcome: CaptureOutcome | None = None
    applied_at: datetime | None = None
    updated_at: datetime


Message4000 = Annotated[str, Field(min_length=1, max_length=4000, pattern=r"\S")]


class CaptureAttachmentIn(ApiModel):
    """Foto, screenshot o PDF (al massimo 5 MB). Il tipo vero si ricava dal contenuto, non da questo campo."""

    mime: Literal["image/png", "image/jpeg", "application/pdf"]
    data_b64: Annotated[str, Field(min_length=4, max_length=7_000_000)]


class _WithAttachments(ApiModel):
    text: Message4000 | None = None
    attachments: list[CaptureAttachmentIn] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def _something(self) -> _WithAttachments:
        if self.text is None and not self.attachments:
            raise ValueError("scrivi qualcosa o allega un file")
        return self


class CaptureCreate(_WithAttachments):
    reference_at: datetime | None = Field(
        default=None, description="Solo ambiente di prova: istante di riferimento per le date relative")


class CaptureMessageIn(_WithAttachments):
    revision: int = Field(ge=1)


class CaptureItemPatch(ApiModel):
    revision: int = Field(ge=1)
    kind: DraftKind | None = None
    subject: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    title: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    due: Due | None = None


class CaptureAnswer(ApiModel):
    revision: int = Field(ge=1)
    question_id: str
    choice: Annotated[str, Field(min_length=1, max_length=80)] = Field(description="id di una scelta o LATER")


class CaptureRevision(ApiModel):
    revision: int = Field(ge=1)


class CaptureConfirm(ApiModel):
    revision: int = Field(ge=1)
    selected_ids: list[Annotated[str, Field(pattern=r"^p\d{1,3}$")]] = Field(max_length=60)


# --- «Ripeti con Passo» (CR-004 O1) --------------------------------------------------------------------------------
# L'audio non compare in nessun modello di risposta. ID di prova, turno e segmento arrivano dal client.


class OralMode(StrEnum):
    LISTEN = "LISTEN"  # ascolta e basta: predefinita, senza indizi
    COACH = "COACH"  # «Aiutami a ripetere»: interviene solo su richiesta (CR-004 O5, serve la 0023)
    ASK = "ASK"  # «Interrogami»: una domanda per turno
    QUICK = "QUICK"  # «Ripasso veloce»: fino a tre punti da rivedere (CR-004 O8, serve la 0025)


class OralSessionState(StrEnum):
    OPEN = "OPEN"
    COMPLETED = "COMPLETED"


class OralRole(StrEnum):
    STUDENT = "STUDENT"
    TUTOR = "TUTOR"


class OralTurnState(StrEnum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    CONFIRMED = "CONFIRMED"


class OralSegmentState(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"
    MANUAL = "MANUAL"


OralText = Annotated[str, Field(max_length=20000)]


class OralConfig(ApiModel):
    stt: Literal["LOCAL", "REPLAY", "REMOTE", "OFF"]
    destination: str | None = Field(description="Dove avviene la trascrizione; null se spenta")
    real_voice_blocked: bool
    modes: list[OralMode]
    max_segment_seconds: int
    max_segment_bytes: int
    retention_hours: int
    keep_days: int
    materials: bool = Field(default=False, description="Materiale e punti attesi (CR-004 O2, serve la 0020)")
    compare: bool = Field(default=False, description="Confronto con il materiale (CR-004 O3, serve la 0021)")
    review: bool = Field(default=False, description="Riscontro, nuova prova ed esiti conservati (CR-004 O4, 0022)")
    map_tool: bool = Field(default=False, description="Mappa come strumento consentito (CR-004 O7, serve la 0024)")
    memory: bool = Field(default=False, description="Memoria, ripasso veloce, agenda e condivisione (CR-004 O8, 0025)")
    remote_settings: bool = Field(default=False,
                                  description="Trascrizione con un modello esterno da Profilo (CR-004 O9, 0026)")


class OralSessionCreate(ApiModel):
    id: UUID
    profile_id: UUID
    subject: Annotated[str, Field(min_length=1, max_length=80, pattern=r"\S")]
    topic: Text200 | None = None
    mode: OralMode = OralMode.LISTEN
    plan_id: UUID | None = None
    block_seq: Annotated[int, Field(ge=1)] | None = None

    @model_validator(mode="after")
    def _block(self) -> OralSessionCreate:
        if (self.plan_id is None) != (self.block_seq is None):
            raise ValueError("planId e blockSeq vanno insieme")
        return self


class OralSpan(ApiModel):
    """Intervallo di caratteri [from, to) nel testo del segmento."""

    start: Annotated[int, Field(ge=0, alias="from")]
    end: Annotated[int, Field(ge=0, alias="to")]


class OralPiece(ApiModel):
    """Allineamento testo-audio della trascrizione originale, per riascoltare un punto."""

    start_ms: int
    end_ms: int
    start: Annotated[int, Field(ge=0, alias="from")]
    end: Annotated[int, Field(ge=0, alias="to")]


class OralSegmentView(ApiModel):
    id: UUID
    ord: int
    started_ms: int
    duration_ms: int
    state: OralSegmentState
    error_code: ErrorCode | None
    text: str | None
    uncertain: list[OralSpan]
    unresolved: bool
    edited: bool
    pieces: list[OralPiece]


class OralTurnView(ApiModel):
    id: UUID
    ord: int
    role: OralRole
    state: OralTurnState
    revision: int
    confirmed_revision: int | None
    corrects_turn_id: UUID | None
    concept_id: str | None = Field(default=None, description="Turno su un solo punto (CR-004 O3)")
    question: str | None = Field(default=None, description="La domanda a cui il turno risponde")
    question_turn_id: UUID | None = Field(default=None, description="Il turno del tutor a cui risponde (CR-004 O5)")
    skipped: bool = Field(default=False, description="Domanda saltata: non è un errore")
    segments: list[OralSegmentView]


class OralMaterialPage(ApiModel):
    page_number: int
    printed_number: int | None
    has_text: bool = Field(description="Falso per una foto: non si può confrontare senza testo")


class OralMaterialSource(ApiModel):
    source_id: UUID
    label: str
    subject: str | None
    pages: list[OralMaterialPage]
    same_subject: bool


class OralSuggestion(ApiModel):
    source_id: UUID
    pages: list[int]
    reason: Literal["PLAN_SESSION", "SAME_SUBJECT_LAST_USED", "COMMITMENT_PAGES"]


class OralMaterials(ApiModel):
    suggested: list[OralSuggestion]
    sources: list[OralMaterialSource]


class OralMaterialSelection(ApiModel):
    source_id: UUID
    pages: Annotated[list[Annotated[int, Field(ge=1, le=20)]], Field(min_length=1, max_length=20)]


class OralMaterialsPut(ApiModel):
    sources: Annotated[list[OralMaterialSelection], Field(max_length=5)] = []
    pasted_text: Annotated[str, Field(max_length=8000)] | None = None
    revision: Annotated[int, Field(ge=1, description="Revisione della prova")]


class OralChosenSource(ApiModel):
    source_id: UUID
    label: str | None
    pages: list[OralMaterialPage]
    available: bool = Field(description="Falso se la fonte è stata eliminata o è cambiata")


class OralRefView(ApiModel):
    source_id: str = Field(description="ID della fonte, oppure «pasted» per gli appunti incollati")
    label: str | None
    page_number: int
    printed_number: int | None
    quote: str | None
    available: bool


class OralConceptView(ApiModel):
    id: str
    title: str
    idea: str
    excluded: bool
    edited: bool
    origin: Literal["CURATED", "RULES", "STUDENT", "MODEL"]
    refs: list[OralRefView]


class OralGridView(ApiModel):
    state: Literal["NONE", "DRAFT", "CONFIRMED", "STALE"]
    revision: int
    reconfirm: bool = Field(description="Era confermata ed è cambiata: serve confermare di nuovo il perimetro")
    concepts: list[OralConceptView]


class OralGridPropose(ApiModel):
    request_id: UUID


class OralConceptPatch(ApiModel):
    revision: Annotated[int, Field(ge=1, description="Revisione della griglia")]
    excluded: bool | None = None
    title: Annotated[str, Field(min_length=1, max_length=120, pattern=r"\S")] | None = None
    idea: Annotated[str, Field(min_length=1, max_length=400, pattern=r"\S")] | None = None


class OralConceptAdd(ApiModel):
    revision: Annotated[int, Field(ge=0, description="Revisione della griglia")]
    source_id: Annotated[str, Field(max_length=40)]
    page_number: Annotated[int, Field(ge=1, le=20)]
    quote: Annotated[str, Field(min_length=3, max_length=400)]
    title: Annotated[str, Field(max_length=120)] | None = None


class OralGridConfirm(ApiModel):
    grid_revision: Annotated[int, Field(ge=1)]


class OralTurnRevision(ApiModel):
    turn_id: UUID
    revision: Annotated[int, Field(ge=1)]


class OralCompareRequest(ApiModel):
    request_id: UUID
    grid_revision: Annotated[int, Field(ge=1)]
    turns: Annotated[list[OralTurnRevision], Field(min_length=1, max_length=40)]
    choices: Annotated[list[Annotated[str, Field(max_length=60)]], Field(max_length=14)] = Field(
        default=[], description="Punti da usare quando due fonti non dicono la stessa cosa")


class OralSourceQuote(ApiModel):
    source_id: str
    label: str | None
    page_number: int
    printed_number: int | None
    quote: str


class OralResult(ApiModel):
    id: UUID
    concept_id: str
    title: str
    status: Literal["EXPOSED", "PARTIAL", "CONTRAST", "NOT_MENTIONED", "TO_VERIFY"]
    reason: str = Field(description="Codice del motivo; la frase per lo studente la scrive il web")
    self_corrected: bool
    turn_id: UUID | None
    student_quotes: list[str]
    source_quotes: list[OralSourceQuote]
    missing: list[str] = Field(description="Etichette di ciò che manca, se il materiale le ha")
    follow_up: bool = Field(default=False, description="Risposta data ripetendo solo questo punto (CR-004 O4)")
    contested: bool = False
    contest_note: str | None = None
    autonomy: Autonomy | None = Field(default=None, description="Con quali indizi (CR-004 O5); null se non si sa")


class OralConflictOption(ApiModel):
    concept_id: str
    title: str
    source_id: str
    label: str | None
    page_number: int
    printed_number: int | None
    quote: str


class OralConflict(ApiModel):
    kind: Literal["REVERSED", "DATE"]
    options: list[OralConflictOption]
    chosen: str | None = Field(description="Punto scelto dallo studente; null finché non sceglie")


class OralComparison(ApiModel):
    mode: Literal["RULES", "LIVE", "REPLAY"]
    engine_version: str
    created_at: datetime
    outdated: bool = Field(description="Ci sono risposte confermate che non sono ancora state confrontate")
    results: list[OralResult]
    conflicts: list[OralConflict]


OralStatusCode = Literal["EXPOSED", "PARTIAL", "CONTRAST", "NOT_MENTIONED", "TO_VERIFY"]


class OralReviewItem(ApiModel):
    concept_id: str
    title: str
    first: OralStatusCode = Field(description="Esito di ciò che era stato detto all'inizio")
    after: OralStatusCode | None = Field(description="Esito dopo aver ripetuto il punto")
    reason: str
    help: Autonomy | None = Field(default=None, description="Aiuto avuto nella risposta più recente (CR-004 O5)")


class OralNextQuestion(ApiModel):
    concept_id: str
    question_text: str
    reason: OralStatusCode


class OralReview(ApiModel):
    """Il riscontro breve. Nessun voto, numero o percentuale."""

    headline: str
    good: list[OralReviewItem] = Field(max_length=3)
    priorities: list[OralReviewItem] = Field(max_length=2)
    others: list[OralReviewItem]
    contested: list[OralReviewItem]
    next: OralNextQuestion | None


class OralOutcomePage(ApiModel):
    source_id: str
    label: str | None
    page_number: int
    printed_number: int | None
    available: bool


class OralOutcome(ApiModel):
    """Ciò che resta di una prova conclusa: senza frasi dello studente né della fonte."""

    concept_id: str
    title: str
    first: OralStatusCode
    after: OralStatusCode | None
    contested: bool
    autonomy: Autonomy | None = Field(default=None, description="Aiuto avuto nella risposta più recente")
    pages: list[OralOutcomePage]
    created_at: datetime


class OralContest(ApiModel):
    contested: bool
    note: Annotated[str, Field(max_length=500)] | None = None


HintUsed = Literal["YES", "NO"]


class OralQuizQuestion(ApiModel):
    """La domanda in attesa di risposta."""

    turn_id: UUID = Field(description="Il turno del tutor")
    concept_id: str | None = Field(description="null per la domanda aperta di partenza")
    text: str
    why: str = Field(description="Perché viene chiesta, a parole")
    can_skip: bool


class OralQuiz(ApiModel):
    question: OralQuizQuestion | None
    move_on: str | None = Field(description="Dopo due tentativi sullo stesso punto: la proposta di passare oltre")
    finished: bool = Field(description="Non ci sono altre domande da fare adesso")


class OralHintView(ApiModel):
    id: UUID
    turn_id: UUID
    concept_id: str
    level: int
    text: str
    reveals: Literal["CUE", "PARTIAL", "SOLUTION"]
    opened: bool
    used: HintUsed | None


class OralHintPoint(ApiModel):
    """Un punto su cui si può chiedere un indizio. L'etichetta non dice la risposta."""

    concept_id: str
    label: str
    levels: int = Field(description="Quanti indizi ci sono in tutto")


class OralMapLink(ApiModel):
    """Un collegamento della mappa sostenuto dalle fonti: i nomi presenti nelle frasi di entrambi i punti."""

    from_id: str
    to_id: str
    names: list[str]


class OralProfileSettings(ApiModel):
    """Strumenti che lo studente può usare mentre ripete. Si sceglie e basta: nessun motivo richiesto."""

    map_allowed: bool = False


class OralToolUse(ApiModel):
    tool: Literal["MAPPA"]


class OralMemoryNote(ApiModel):
    """Una frase sul progresso, solo quando due tentativi comparabili la documentano."""

    concept_id: str
    text: str


class OralMemoryPoint(ApiModel):
    concept_id: str
    title: str
    subject: str
    session_id: UUID = Field(description="L'ultima prova in cui il punto è stato ripetuto")
    why: str
    due: date
    due_now: bool


class OralMemoryView(ApiModel):
    points: list[OralMemoryPoint]
    quick_subject: str | None = Field(description="La materia del ripasso veloce di oggi")
    quick: list[str] = Field(description="Al massimo tre punti del ripasso veloce di oggi")


class OralQuickStart(ApiModel):
    id: UUID
    profile_id: UUID


class OralReviewExisting(ApiModel):
    commitment_id: UUID
    day: date
    minutes: int


class OralReviewPreview(ApiModel):
    session_id: UUID
    subject: str
    title: str
    day: date
    minutes: int
    max_minutes: int = Field(description="Un solo blocco: non più della durata di un blocco del profilo")
    existing: OralReviewExisting | None


class OralReviewCreate(ApiModel):
    id: UUID
    session_id: UUID
    day: date
    minutes: Annotated[int, Field(ge=5, le=60)]


class OralReviewLink(ApiModel):
    commitment_id: UUID
    day: date
    minutes: int
    title: str
    existing: bool = Field(description="Vero se il ripasso c'era già: non è stato creato niente")


OralAudience = Literal["FAMILY", "TUTOR"]


class OralShareDraft(ApiModel):
    session_id: UUID
    audience: OralAudience
    concept_ids: Annotated[list[Annotated[str, Field(max_length=60)]], Field(min_length=1, max_length=14)]
    days: Annotated[int, Field(ge=1, le=30)] = 7


class OralShareCreate(OralShareDraft):
    id: UUID


class OralShareItem(ApiModel):
    title: str
    first: str
    after: str | None
    autonomy: Autonomy | None
    pages: list[int]


class OralShareSnapshot(ApiModel):
    """Ciò che si condivide: nessun audio, nessuna frase, nessuna nota e nessuna contestazione."""

    subject: str
    topic: str | None
    day: date
    items: list[OralShareItem]


class OralShare(ApiModel):
    id: UUID
    session_id: UUID
    audience: OralAudience
    created_at: datetime
    expires_at: datetime
    snapshot: OralShareSnapshot | None


class OralShareExpiry(ApiModel):
    days: Annotated[int, Field(ge=1, le=30)]


class OralSessionView(ApiModel):
    id: UUID
    profile_id: UUID
    subject: str
    topic: str | None
    mode: OralMode
    state: OralSessionState
    plan_id: UUID | None
    block_seq: int | None
    block_label: str | None
    active_seconds: int
    revision: int
    created_at: datetime
    expires_at: datetime
    keep_until: datetime | None
    text_kept: bool
    turns: list[OralTurnView]
    grid: OralGridView | None = None
    materials: list[OralChosenSource] = []
    pasted_text: str | None = None
    compare_ready: bool = False
    compare_blocked: Literal["NO_SOURCE", "NO_TEXT", "GRID_NOT_CONFIRMED", "GRID_STALE"] | None = None
    comparison: OralComparison | None = None
    review: OralReview | None = None
    outcomes: list[OralOutcome] = []
    evidence_kept: bool = Field(default=True, description="Falso se gli esiti conservati non hanno più le frasi")
    quiz: OralQuiz | None = Field(default=None, description="Domande (CR-004 O5, serve la 0023)")
    hints: list[OralHintView] = []
    hint_points: list[OralHintPoint] = []
    map_links: list[OralMapLink] = Field(default=[], description="Collegamenti della mappa (CR-004 O7)")
    tools: list[Literal["MAPPA"]] = Field(default=[], description="Strumenti consentiti usati nella prova")
    memory_notes: list[OralMemoryNote] = Field(default=[], description="Progressi documentati (CR-004 O8)")


class OralTurnCreate(ApiModel):
    id: UUID
    corrects_turn_id: UUID | None = None
    concept_id: Annotated[str, Field(max_length=60)] | None = Field(default=None, description="Ripeti solo un punto")
    question_turn_id: UUID | None = Field(default=None, description="La domanda del tutor a cui si risponde")


class OralNext(ApiModel):
    request_id: UUID
    concept_id: Annotated[str, Field(max_length=60)] | None = Field(default=None, description="Il punto scelto")


class OralHintRequest(ApiModel):
    request_id: UUID
    concept_id: Annotated[str, Field(min_length=2, max_length=60)]


class OralHintPut(ApiModel):
    used: HintUsed | None = None
    opened: bool | None = Field(default=None, description="L'indizio è stato mostrato")


class OralTurnClose(ApiModel):
    segments: Annotated[int, Field(ge=0, le=100, description="Quanti segmenti audio ha registrato il client")]


class OralSegmentText(ApiModel):
    id: UUID
    text: OralText
    unresolved: bool = False


class OralTextPut(ApiModel):
    revision: Annotated[int, Field(ge=1)]
    segments: Annotated[list[OralSegmentText], Field(max_length=101)] = []
    manual: OralText | None = Field(default=None, description="Testo a mano per tutto il turno; vuoto lo toglie")


class OralConfirm(ApiModel):
    revision: Annotated[int, Field(ge=1)]


class OralActive(ApiModel):
    seconds: Annotated[int, Field(ge=0, le=86400)]


class OralFinish(ApiModel):
    keep_text: bool
    keep_results: Annotated[list[Annotated[str, Field(max_length=60)]], Field(max_length=14)] = Field(
        default=[], description="Punti di cui conservare l'esito (CR-004 O4). Vuoto: nessuno")


# --- CR-004 O9 · trascrizione con un modello esterno (/v1/household/oral-stt) ------------------------------------


class SttProviderId(StrEnum):
    OPENROUTER = "OPENROUTER"
    OPENAI = "OPENAI"
    GROQ = "GROQ"


class OralSttPut(ApiModel):
    provider: SttProviderId
    model: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$")]
    key: SecretStr | None = Field(default=None, description="Chiave del fornitore. Si omette se il fornitore resta lo "
                                  "stesso. Non torna mai in nessuna risposta")
    accept_send: Literal[True]

    @field_validator("key")
    @classmethod
    def _key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        key = value.get_secret_value().strip()
        # Solo caratteri stampabili: una chiave va in un'intestazione HTTP.
        if not 16 <= len(key) <= 400 or any(not "!" <= c <= "~" for c in key):
            raise ValueError("chiave non valida")
        return SecretStr(key)

    @field_validator("model")
    @classmethod
    def _model(cls, value: str) -> str:
        if value.startswith(("sk-", "gsk_")):  # una chiave scritta nel campo sbagliato si vedrebbe in chiaro
            raise ValueError("modello non valido")
        return value


class SttProviderInfo(ApiModel):
    id: SttProviderId
    label: str
    default_model: str
    models: list[str]


class OralSttView(ApiModel):
    configured: bool
    provider: SttProviderId | None = None
    model: str | None = None
    key_last4: str | None = None
    updated_at: datetime | None = None
    needs_key: bool = Field(default=False, description="La chiave salvata non si legge più: va reinserita")
    real_voice_blocked: bool
    test_provider: bool = Field(default=False, description="Solo in locale: le richieste vanno a un fornitore finto")
    providers: list[SttProviderInfo]
