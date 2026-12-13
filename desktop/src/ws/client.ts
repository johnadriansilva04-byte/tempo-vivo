import { useWinnyStore } from "../store/winnyStore";

export interface WsMessage {
  type: string;
  id?: string;
  ts?: number;
  payload?: Record<string, any>;
}

class WinnyWsClient {
  private socket: WebSocket | null = null;
  private pendingPings: Map<string, number> = new Map();
  private reconnectTimer: number | null = null;
  private currentPort: number | null = null;
  private currentToken: string | null = null;
  private isExplicitDisconnect: boolean = false;

  public connect(port: number, token: string) {
    if (
      this.socket &&
      (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING) &&
      this.currentPort === port &&
      this.currentToken === token
    ) {
      return;
    }

    if (this.socket) {
      try {
        this.socket.close();
      } catch (_e) {}
      this.socket = null;
    }

    this.currentPort = port;
    this.currentToken = token;
    this.isExplicitDisconnect = false;

    const store = useWinnyStore.getState();
    store.setConnectionInfo(port, token);
    store.setStatus("connecting");
    store.setLastError(null);

    const wsUrl = `ws://127.0.0.1:${port}/ws`;
    console.log(`[WS] Connecting to ${wsUrl}...`);

    try {
      this.socket = new WebSocket(wsUrl);
    } catch (err: any) {
      console.error("[WS] Connection creation failed:", err);
      store.setStatus("error");
      store.setLastError(err.message || "Failed to initialize WebSocket");
      return;
    }

    const currentSocket = this.socket;

    this.socket.onopen = () => {
      console.log("[WS] Connection opened. Sending auth token...");
      store.setStatus("authenticating");

      // Send auth message immediately
      this.send("auth", { token });
    };

    this.socket.onmessage = (event) => {
      try {
        const msg: WsMessage = JSON.parse(event.data);
        this.handleMessage(msg);
      } catch (e) {
        console.error("[WS] Failed to parse message:", event.data, e);
      }
    };

    this.socket.onerror = (event) => {
      console.error("[WS] Error:", event);
      store.setStatus("error");
      store.setLastError("WebSocket connection encountered an error");
    };

    this.socket.onclose = (event) => {
      console.log(`[WS] Closed (code: ${event.code}, reason: ${event.reason})`);
      if (this.socket === currentSocket) {
        this.socket = null;
      }
      store.setStatus("disconnected");

      if (!this.isExplicitDisconnect && this.currentPort && this.currentToken) {
        this.scheduleReconnect();
      }
    };
  }

  private handleMessage(msg: WsMessage) {
    const store = useWinnyStore.getState();
    const type = msg.type;
    const payload = msg.payload || {};

    switch (type) {
      case "auth_ok":
        console.log("[WS] Authenticated successfully with sidecar.");
        store.setStatus("connected");
        store.setLastError(null);
        break;

      case "pong": {
        const sendTime = msg.id ? this.pendingPings.get(msg.id) : null;
        if (sendTime) {
          const latency = Math.round(performance.now() - sendTime);
          store.setPingLatency(latency);
          this.pendingPings.delete(msg.id!);
          console.log(`[WS] Pong received! Round-trip latency: ${latency} ms`);
        } else {
          store.setPingLatency(0);
        }
        break;
      }

      case "state":
      case "mascot": {
        const mascotVal = payload.value || payload.state || (payload.payload && (payload.payload.value || payload.payload.state));
        if (mascotVal) {
          store.setMascotState(mascotVal);
        }
        break;
      }

      case "amplitude":
        if (typeof payload.value === "number") {
          store.setLipSyncAmplitude(payload.value);
        } else if (payload.payload && typeof payload.payload.value === "number") {
          store.setLipSyncAmplitude(payload.payload.value);
        }
        break;

      case "user_speech": {
        const speechText = payload.text || (payload.payload && payload.payload.text);
        if (speechText) {
          store.addMessage("user", speechText);
        }
        break;
      }

      case "tool_call":
        if (payload.name) {
          store.addToolCall(payload.name, payload.summary || `Running ${payload.name}...`);
        }
        break;

      case "tool_result":
        if (payload.name) {
          store.setToolResult(payload.name, !!payload.ok, payload.summary || "");
        }
        break;

      case "assistant_delta": {
        const deltaText = payload.text || (payload.payload && payload.payload.text);
        if (deltaText) {
          store.appendStreamingText(deltaText);
        }
        break;
      }

      case "assistant_done":
        store.finishStreamingText();
        break;

      case "confirm_request":
        if (payload.action_id) {
          store.setPendingConfirmation({
            actionId: payload.action_id,
            tier: payload.tier || "T2",
            summary: payload.summary || "Action requires confirmation",
            details: payload.details || "",
            dangerLevel: payload.danger_level || "medium",
            timeoutSeconds: payload.timeout_seconds || 30.0,
            createdAt: Date.now(),
          });
          store.setChatOpen(true);
        }
        break;

      case "presence": {
        const mode = payload.mode || (payload.payload && payload.payload.mode);
        if (mode === "presence" || mode === "compact") {
          store.setPresence(mode);
        }
        break;
      }

      case "suggestions":
        if (Array.isArray(payload.actions)) {
          store.setSuggestedActions(payload.actions);
        }
        break;

      case "error":
        console.error("[WS] Sidecar error:", payload);
        store.setLastError(`${payload.code || "ERROR"}: ${payload.message || "Unknown error"}`);
        break;

      default:
        console.log("[WS] Received unhandled message:", type, payload);
    }
  }

  public send(type: string, payload: Record<string, any> = {}): string {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) {
      console.warn("[WS] Cannot send message, socket not open");
      return "";
    }

    const id = `msg-${Date.now()}-${Math.random().toString(36).substring(2, 7)}`;
    const msg: WsMessage = {
      type,
      id,
      ts: Date.now() / 1000,
      payload,
    };

    this.socket.send(JSON.stringify(msg));
    return id;
  }

  public sendPing(data: string = "ping"): string {
    const id = this.send("ping", { data });
    if (id) {
      this.pendingPings.set(id, performance.now());
    }
    return id;
  }

  public sendUserText(text: string) {
    const store = useWinnyStore.getState();
    store.startUserQuery(text);
    this.send("user_text", { text });
  }

  public sendConfirmResponse(actionId: string, confirmed: boolean) {
    this.send("confirm_response", {
      action_id: actionId,
      confirmed,
    });
    useWinnyStore.getState().setPendingConfirmation(null);
  }

  public sendPtt(action: "start" | "stop") {
    this.send("ptt", { action });
  }

  public sendVoicePttPress() {
    this.sendPtt("start");
  }

  public sendVoicePttRelease() {
    this.sendPtt("stop");
  }

  public sendVoiceToggle(active: boolean) {
    this.send(active ? "voice_start" : "voice_stop", {});
  }

  public disconnect() {
    this.isExplicitDisconnect = true;
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.socket) {
      this.socket.close();
      this.socket = null;
    }
    useWinnyStore.getState().setStatus("disconnected");
  }

  private scheduleReconnect() {
    if (this.reconnectTimer) return;
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      if (!this.isExplicitDisconnect && this.currentPort && this.currentToken) {
        console.log("[WS] Attempting auto-reconnect...");
        this.connect(this.currentPort, this.currentToken);
      }
    }, 2000);
  }
}

export const wsClient = new WinnyWsClient();
