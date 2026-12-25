/** Chiamate di «Ripeti con Passo». L'audio parte solo da putSegment, solo dopo «Ho finito». */
import { api } from "../../api/client";
import type {
  OralConfig, OralMaterials, OralMemoryView, OralMode, OralReviewLink, OralReviewPreview, OralSessionView, OralShare,
  OralShareDraft, OralShareSnapshot,
} from "../../api/types";
import type { BlockRef, LocalSegment, Selection } from "./model";

const S = "/v1/oral/sessions";
const T = "/v1/oral/turns";

export const oralApi = {
  config: () => api<OralConfig>("/v1/oral/config"),
  open: (profileId: string) => api<OralSessionView[]>(`/v1/profiles/${profileId}/oral?open=true`),
  get: (id: string) => api<OralSessionView>(`${S}/${id}`),
  create: (body: { id: string; profileId: string; subject: string; topic: string | null; mode: OralMode },
    block: BlockRef | null) =>
    api<OralSessionView>(S, { method: "POST",
      body: { ...body, planId: block?.planId ?? null, blockSeq: block?.blockSeq ?? null } }),
  materials: (profileId: string, subject: string, block: BlockRef | null) => {
    const q = new URLSearchParams({ profileId, subject });
    if (block) { q.set("planId", block.planId); q.set("blockSeq", String(block.blockSeq)); }
    return api<OralMaterials>(`/v1/oral/materials?${q.toString()}`);
  },
  putMaterials: (id: string, revision: number, selection: Selection) =>
    api<OralSessionView>(`${S}/${id}/materials`, { method: "PUT", body: {
      revision, pastedText: selection.pastedText,
      sources: selection.sources.map(({ sourceId, pages }) => ({ sourceId, pages })) } }),
  propose: (id: string, requestId: string) =>
    api<OralSessionView>(`${S}/${id}/concepts`, { method: "POST", body: { requestId } }),
  patchConcept: (id: string, conceptId: string,
    body: { revision: number; excluded?: boolean; title?: string; idea?: string }) =>
    api<OralSessionView>(`${S}/${id}/concepts/${conceptId}`, { method: "PATCH", body }),
  addConcept: (id: string, body: { revision: number; sourceId: string; pageNumber: number; quote: string;
    title: string | null }) => api<OralSessionView>(`${S}/${id}/grid/concepts`, { method: "POST", body }),
  confirmGrid: (id: string, gridRevision: number) =>
    api<OralSessionView>(`${S}/${id}/grid/confirm`, { method: "POST", body: { gridRevision } }),
  compare: (id: string, body: { requestId: string; gridRevision: number;
    turns: { turnId: string; revision: number }[]; choices?: string[] }) =>
    api<OralSessionView>(`${S}/${id}/compare`, { method: "POST", body }),
  addTurn: (sessionId: string, id: string, correctsTurnId: string | null, conceptId: string | null = null,
    questionTurnId: string | null = null) =>
    api<unknown>(`${S}/${sessionId}/turns`, { method: "POST",
      body: { id, correctsTurnId, conceptId, ...(questionTurnId ? { questionTurnId } : {}) } }),
  next: (sessionId: string, requestId: string, conceptId: string | null) =>
    api<OralSessionView>(`${S}/${sessionId}/next`, { method: "POST", body: { requestId, conceptId } }),
  skip: (turnId: string) => api<OralSessionView>(`${T}/${turnId}/skip`, { method: "POST" }),
  hint: (turnId: string, requestId: string, conceptId: string) =>
    api<OralSessionView>(`${T}/${turnId}/hints`, { method: "POST", body: { requestId, conceptId } }),
  putHint: (turnId: string, hintId: string, body: { used?: "YES" | "NO" | null; opened?: boolean }) =>
    api<OralSessionView>(`${T}/${turnId}/hints/${hintId}`, { method: "PUT", body }),
  removeTurn: (turnId: string) => api<OralSessionView>(`${T}/${turnId}`, { method: "DELETE" }),
  contest: (sessionId: string, evidenceId: string, contested: boolean, note: string | null) =>
    api<OralSessionView>(`${S}/${sessionId}/evidence/${evidenceId}/contest`,
      { method: "PUT", body: { contested, note } }),
  all: (profileId: string) => api<OralSessionView[]>(`/v1/profiles/${profileId}/oral`),
  putSegment: (turnId: string, s: LocalSegment) =>
    api<OralSessionView>(`${T}/${turnId}/segments/${s.id}?ord=${s.ord}&startedMs=${s.startedMs}&durationMs=${s.durationMs}`,
      { method: "PUT", raw: s.blob }),
  close: (turnId: string, segments: number) => api<unknown>(`${T}/${turnId}/close`, { method: "POST", body: { segments } }),
  putText: (turnId: string, revision: number, segments: { id: string; text: string; unresolved: boolean }[],
    manual: string | null) => api<unknown>(`${T}/${turnId}/text`, { method: "PUT", body: { revision, segments, manual } }),
  confirm: (turnId: string, revision: number) =>
    api<unknown>(`${T}/${turnId}/confirm`, { method: "POST", body: { revision } }),
  active: (sessionId: string, seconds: number) =>
    api<unknown>(`${S}/${sessionId}/active`, { method: "POST", body: { seconds } }),
  finish: (sessionId: string, keepText: boolean, keepResults: string[] = []) =>
    api<unknown>(`${S}/${sessionId}/finish`, { method: "POST", body: { keepText, keepResults } }),
  discard: (sessionId: string) => api<void>(`${S}/${sessionId}/discard`, { method: "POST" }),
  settings: (profileId: string) => api<{ mapAllowed: boolean }>(`/v1/profiles/${profileId}/oral-settings`),
  putSettings: (profileId: string, mapAllowed: boolean) =>
    api<{ mapAllowed: boolean }>(`/v1/profiles/${profileId}/oral-settings`, { method: "PUT", body: { mapAllowed } }),
  useMap: (sessionId: string) =>
    api<OralSessionView>(`${S}/${sessionId}/tools`, { method: "POST", body: { tool: "MAPPA" } }),
  remove: (sessionId: string) => api<void>(`${S}/${sessionId}`, { method: "DELETE" }),
  // CR-004 O8
  memory: (profileId: string) => api<OralMemoryView>(`/v1/profiles/${profileId}/oral-memory`),
  quick: (id: string, profileId: string) =>
    api<OralSessionView>("/v1/oral/quick", { method: "POST", body: { id, profileId } }),
  reviewPreview: (sessionId: string) => api<OralReviewPreview>(`${S}/${sessionId}/review-preview`),
  review: (body: { id: string; sessionId: string; day: string; minutes: number }) =>
    api<OralReviewLink>("/v1/oral/reviews", { method: "POST", body }),
  sharePreview: (body: OralShareDraft) =>
    api<OralShareSnapshot>("/v1/oral/shares/preview", { method: "POST", body }),
  share: (body: OralShareDraft & { id: string }) => api<OralShare>("/v1/oral/shares", { method: "POST", body }),
  shares: (profileId: string) => api<OralShare[]>(`/v1/profiles/${profileId}/oral-shares`),
  shared: (shareId: string) => api<OralShare>(`/v1/oral/shares/${shareId}`),
  revokeShare: (shareId: string) => api<OralShare>(`/v1/oral/shares/${shareId}/revoke`, { method: "PUT" }),
  shareExpiry: (shareId: string, days: number) =>
    api<OralShare>(`/v1/oral/shares/${shareId}/expiry`, { method: "PUT", body: { days } }),
};
