"use client";

import { useEffect, useRef, useState } from "react";

import { getApiBaseUrl } from "@/lib/api";

export type RealtimeStatus = "idle" | "connecting" | "live" | "reconnecting";

interface RealtimeEventPayload {
  event_id?: string;
  type?: string;
  entity_id?: string;
  version?: number;
  occurred_at?: string;
}

export interface UseRealtimeSyncOptions {
  path: string | null;
  token?: string | null;
  getProtocols?: () => Promise<string[]>;
  enabled?: boolean;
  onSync: () => void | Promise<void>;
}

export function buildWebSocketUrl(path: string, token?: string | null): string {
  const wsBase = getApiBaseUrl().replace(/^http/i, "ws");
  const separator = path.includes("?") ? "&" : "?";
  return token
    ? `${wsBase}${path}${separator}token=${encodeURIComponent(token)}`
    : `${wsBase}${path}`;
}

export function computeBackoffMs(attempt: number): number {
  return Math.min(30_000, 1000 * 2 ** Math.min(attempt, 5));
}

export function useRealtimeSync({
  path,
  token,
  getProtocols,
  enabled = true,
  onSync,
}: UseRealtimeSyncOptions): RealtimeStatus {
  const [status, setStatus] = useState<RealtimeStatus>("idle");
  const onSyncRef = useRef(onSync);
  onSyncRef.current = onSync;

  useEffect(() => {
    if (!enabled || !path) {
      setStatus("idle");
      return;
    }

    let disposed = false;
    let ws: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let attempt = 0;
    let hasConnectedBefore = false;
    const seenEventIds = new Set<string>();

    function scheduleReconnect() {
      if (disposed) return;
      setStatus("reconnecting");
      timer = setTimeout(() => void connect(), computeBackoffMs(attempt));
      attempt += 1;
    }

    async function connect() {
      if (disposed || !path) return;
      setStatus(hasConnectedBefore ? "reconnecting" : "connecting");

      let socket: WebSocket;
      try {
        const protocols = await getProtocols?.();
        if (disposed) return;
        socket = new WebSocket(buildWebSocketUrl(path, token), protocols);
      } catch {
        scheduleReconnect();
        return;
      }
      ws = socket;

      socket.onopen = () => {
        if (disposed) {
          socket.close();
          return;
        }
        const isReconnect = hasConnectedBefore;
        hasConnectedBefore = true;
        attempt = 0;
        setStatus("live");
        if (isReconnect) {
          void onSyncRef.current();
        }
      };

      socket.onmessage = (event) => {
        if (disposed || typeof event.data !== "string") return;
        if (event.data === "pong") return;
        try {
          const parsed = JSON.parse(event.data) as RealtimeEventPayload;
          if (parsed.event_id) {
            if (seenEventIds.has(parsed.event_id)) return;
            if (seenEventIds.size >= 200) seenEventIds.clear();
            seenEventIds.add(parsed.event_id);
          }
        } catch {
          // Non-JSON keepalive ignored
          return;
        }
        void onSyncRef.current();
      };

      socket.onclose = scheduleReconnect;

      socket.onerror = () => {
        socket.close();
      };
    }

    void connect();

    return () => {
      disposed = true;
      if (timer) clearTimeout(timer);
      if (ws && ws.readyState < WebSocket.CLOSING) {
        ws.close();
      }
    };
  }, [enabled, getProtocols, path, token]);

  return status;
}
