'use client';

import { useEffect, useRef, useState } from 'react';

import {
  type PageColorizedEvent,
  ReconnectingReaderSocket,
  type SocketStatus,
} from '@/lib/websocket';
import { useAuthStore } from '@/store/useAuthStore';

export interface UseWebSocketResult {
  status: SocketStatus;
  /** Subscribe to `page_colorized` pushes; returns an unsubscribe function. */
  onPageColorized: (listener: (event: PageColorizedEvent) => void) => () => void;
}

/**
 * Thin hook wrapping the already-built `ReconnectingReaderSocket` (P6.4's
 * client, `lib/websocket.ts`) — connect/reconnect/backoff already lives
 * inside that class; this hook just owns its lifecycle against React and
 * the real signed-in session. Mounted once per reader page (in
 * `ReaderView`), not per `PageView` instance — one socket serves every
 * page in the chapter, matching `/ws/reader/{user_id}`'s per-user (not
 * per-page) scope.
 */
export function useWebSocket(): UseWebSocketResult {
  const session = useAuthStore((state) => state.session);
  const socketRef = useRef<ReconnectingReaderSocket | null>(null);
  const [status, setStatus] = useState<SocketStatus>('connecting');
  const pageColorizedListenersRef = useRef(new Set<(event: PageColorizedEvent) => void>());

  useEffect(() => {
    if (!session) return;

    const socket = new ReconnectingReaderSocket(session.user.id, session.token);
    socketRef.current = socket;

    const unsubscribeStatus = socket.onStatusChange(setStatus);
    const unsubscribePageColorized = socket.onPageColorized((event) => {
      pageColorizedListenersRef.current.forEach((listener) => listener(event));
    });

    socket.connect();

    return () => {
      unsubscribeStatus();
      unsubscribePageColorized();
      socket.close();
      socketRef.current = null;
    };
  }, [session]);

  return {
    status,
    onPageColorized: (listener) => {
      pageColorizedListenersRef.current.add(listener);
      return () => pageColorizedListenersRef.current.delete(listener);
    },
  };
}
