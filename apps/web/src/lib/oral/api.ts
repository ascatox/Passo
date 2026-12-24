/** Chiamate di «Ripeti con Passo». L'audio parte solo da putSegment, solo dopo «Ho finito». */
import { api } from "../../api/client";
import type { OralConfig, OralSessionView } from "../../api/types";
import type { LocalSegment } from "./model";

const S = "/v1/oral/sessions";
const T = "/v1/oral/turns";

export const oralApi = {
  config: () => api<OralConfig>("/v1/oral/config"),
  open: (profileId: string) => api<OralSessionView[]>(`/v1/profiles/${profileId}/oral?open=true`),
  get: (id: string) => api<OralSessionView>(`${S}/${id}`),
  create: (body: { id: string; profileId: string; subject: string; topic: string | null }) =>
    api<OralSessionView>(S, { method: "POST", body: { ...body, mode: "LISTEN", planId: null, blockSeq: null } }),
  addTurn: (sessionId: string, id: string, correctsTurnId: string | null) =>
    api<unknown>(`${S}/${sessionId}/turns`, { method: "POST", body: { id, correctsTurnId } }),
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
  finish: (sessionId: string, keepText: boolean) =>
    api<unknown>(`${S}/${sessionId}/finish`, { method: "POST", body: { keepText } }),
  discard: (sessionId: string) => api<void>(`${S}/${sessionId}/discard`, { method: "POST" }),
  remove: (sessionId: string) => api<void>(`${S}/${sessionId}`, { method: "DELETE" }),
};
