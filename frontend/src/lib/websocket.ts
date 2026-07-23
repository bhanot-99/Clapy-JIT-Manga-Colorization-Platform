/**
 * Reconnecting WebSocket client for `/ws/reader/{user_id}` (backend P6.4).
 * Built ahead of its real caller — the reader UI (`useWebSocket` hook,
 * design.md §8.7) lands in Phase 8. Reconnects with exponential backoff +
 * jitter, mirroring backend/src/utils/retry.py's defaults (rules.md §2.4).
 */

/** Mirrors backend/src/schemas/websocket.py::PageColorizedEvent exactly. */
export interface PageColorizedEvent {
  event: 'page_colorized';
  manga_id: string;
  chapter: string;
  page: string;
  image_url: string;
  ttl_remaining_hours: number;
  next_page_eta_ms: number | null;
}

type Listener = (event: PageColorizedEvent) => void;
export type SocketStatus = 'connecting' | 'open' | 'closed';
type StatusListener = (status: SocketStatus) => void;

const BASE_DELAY_MS = 1000;
const MAX_DELAY_MS = 30_000;

export class ReconnectingReaderSocket {
  private socket: WebSocket | null = null;
  private attempt = 0;
  private closedByCaller = false;
  private readonly listeners = new Set<Listener>();
  private readonly statusListeners = new Set<StatusListener>();

  constructor(
    private readonly userId: string,
    private readonly token: string,
    private readonly wsBaseUrl = process.env.NEXT_PUBLIC_WS_URL ?? 'ws://localhost:8000',
  ) {}

  connect(): void {
    this.closedByCaller = false;
    this.emitStatus('connecting');
    const url = `${this.wsBaseUrl}/ws/reader/${this.userId}?token=${encodeURIComponent(this.token)}`;
    this.socket = new WebSocket(url);

    this.socket.onopen = () => {
      this.attempt = 0;
      this.emitStatus('open');
    };
    this.socket.onmessage = (raw) => {
      try {
        const parsed = JSON.parse(String(raw.data)) as PageColorizedEvent;
        this.listeners.forEach((listener) => listener(parsed));
      } catch {
        // Malformed payload — drop silently, do not crash the socket.
      }
    };
    this.socket.onclose = () => {
      this.emitStatus('closed');
      if (!this.closedByCaller) this.scheduleReconnect();
    };
    this.socket.onerror = () => {
      this.socket?.close();
    };
  }

  private scheduleReconnect(): void {
    const delay = Math.min(BASE_DELAY_MS * 2 ** this.attempt, MAX_DELAY_MS);
    const jitter = delay * 0.2 * Math.random();
    this.attempt += 1;
    setTimeout(() => this.connect(), delay + jitter);
  }

  private emitStatus(status: SocketStatus): void {
    this.statusListeners.forEach((listener) => listener(status));
  }

  onPageColorized(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  onStatusChange(listener: StatusListener): () => void {
    this.statusListeners.add(listener);
    return () => this.statusListeners.delete(listener);
  }

  close(): void {
    this.closedByCaller = true;
    this.emitStatus('closed');
    this.socket?.close();
  }
}
