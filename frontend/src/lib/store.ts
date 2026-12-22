"use client";

import { create } from "zustand";
import { WS_URL, get } from "./api";
import type { AgentMessage, Alert, Approval, Decision, Snapshot } from "./types";

interface Store {
  connected: boolean;
  snapshot: Snapshot | null;
  decisions: Decision[];
  messages: AgentMessage[];
  alerts: Alert[];
  approvals: Approval[];
  selected: string | null; // inspected entity id
  select: (id: string | null) => void;
  cameraMode: "follow" | "overhead" | "tour";
  toggleCamera: () => void;
  autoplay: boolean;
  setAutoplay: (on: boolean) => void;
  quality: "high" | "low";
  setQuality: (q: "high" | "low") => void;
  connect: () => () => void;
}

const cap = <T,>(arr: T[], n: number) => (arr.length > n ? arr.slice(arr.length - n) : arr);

export const useSim = create<Store>((set, getState) => ({
  connected: false,
  snapshot: null,
  decisions: [],
  messages: [],
  alerts: [],
  approvals: [],
  selected: null,
  select: (id) => set({ selected: id }),
  cameraMode: "follow",
  // Leaving the tour camera (V or the view button) also stops autoplay.
  toggleCamera: () =>
    set((s) =>
      s.cameraMode === "tour"
        ? { cameraMode: "follow", autoplay: false }
        : { cameraMode: s.cameraMode === "follow" ? "overhead" : "follow" },
    ),
  autoplay: false,
  setAutoplay: (on) => set({ autoplay: on, cameraMode: on ? "tour" : "follow", selected: null }),
  quality: "high", // "?lite" in the URL switches to low on mount (see HospitalScene)
  setQuality: (quality) => set({ quality }),
  connect: () => {
    let ws: WebSocket | null = null;
    let closed = false;
    let retry: ReturnType<typeof setTimeout> | undefined;

    const seed = async () => {
      try {
        const [decisions, messages, alerts, approvals] = await Promise.all([
          get<Decision[]>("/api/decisions?limit=120"),
          get<AgentMessage[]>("/api/messages?limit=150"),
          get<Alert[]>("/api/alerts?limit=60"),
          get<Approval[]>("/api/approvals"),
        ]);
        set({
          decisions: decisions.reverse(),
          messages: messages.reverse(),
          alerts: alerts.reverse(),
          approvals,
        });
      } catch {
        /* backend not up yet */
      }
    };

    const open = () => {
      ws = new WebSocket(WS_URL);
      ws.onopen = () => {
        set({ connected: true });
        seed();
      };
      ws.onclose = () => {
        set({ connected: false });
        if (!closed) retry = setTimeout(open, 1500);
      };
      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        if (msg.type !== "tick") return;
        const s = getState();
        const decisions = [...s.decisions];
        const messages = [...s.messages];
        const alerts = [...s.alerts];
        let approvals = s.approvals;
        for (const e of msg.events as { kind: string; data: never }[]) {
          if (e.kind === "decision") decisions.push(e.data);
          else if (e.kind === "message") messages.push(e.data);
          else if (e.kind === "alert") alerts.push(e.data);
          else if (e.kind === "approval") {
            const a = e.data as Approval;
            approvals = [...approvals.filter((x) => x.id !== a.id), a].filter((x) => x.status === "pending");
          }
        }
        set({
          snapshot: msg.state,
          decisions: cap(decisions, 200),
          messages: cap(messages, 250),
          alerts: cap(alerts, 80),
          approvals,
        });
      };
    };
    open();
    return () => {
      closed = true;
      clearTimeout(retry);
      ws?.close();
    };
  },
}));
