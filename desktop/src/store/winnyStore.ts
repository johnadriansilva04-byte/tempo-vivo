import { create } from "zustand";

export type ConnectionStatus =
  | "disconnected"
  | "connecting"
  | "authenticating"
  | "connected"
  | "error";

export type MascotState =
  | "idle"
  | "listening"
  | "thinking"
  | "speaking"
  | "working"
  | "happy"
  | "greeting"
  | "error"
  | "sleeping";

export interface SuggestedAction {
  label: string;
  prompt: string;
  icon?: string;
}

export function computeContextualSuggestions(
  lastText: string = "",
  tools: ToolExecution[] = []
): SuggestedAction[] {
  const lower = lastText.toLowerCase();

  // 1. Files & Downloads context
  if (
    lower.includes("download") ||
    lower.includes("file") ||
    lower.includes("folder") ||
    tools.some((t) => t.name.includes("file") || t.name.includes("download"))
  ) {
    return [
      { label: "Organize", prompt: "Organize my Downloads folder by file type and preview first.", icon: "folder" },
      { label: "Preview", prompt: "Show a preview of how my organized folders will look.", icon: "file" },
      { label: "Recent", prompt: "List the 5 newest files in my Downloads folder.", icon: "folder" },
      { label: "PDF", prompt: "Summarize the most recent PDF in Downloads.", icon: "file" },
      { label: "Open", prompt: "Open Downloads folder in File Explorer.", icon: "folder" },
    ];
  }

  // 2. Code & Development context
  if (
    lower.includes("code") ||
    lower.includes("git") ||
    lower.includes("repo") ||
    lower.includes("script") ||
    lower.includes("terminal") ||
    tools.some((t) => t.name.includes("shell") || t.name.includes("app"))
  ) {
    return [
      { label: "Code", prompt: "Open Visual Studio Code in current project", icon: "code" },
      { label: "Git", prompt: "Check git status and branch in current repository", icon: "code" },
      { label: "Terminal", prompt: "Open terminal and show active directory", icon: "terminal" },
      { label: "Test", prompt: "Run project tests and report results", icon: "code" },
      { label: "Diff", prompt: "Show git diff of uncommitted changes", icon: "code" },
    ];
  }

  // 3. Web & Search context
  if (
    lower.includes("search") ||
    lower.includes("web") ||
    lower.includes("google") ||
    lower.includes("http") ||
    tools.some((t) => t.name.includes("browser") || t.name.includes("web"))
  ) {
    return [
      { label: "Search", prompt: "Search the web for top trending AI tools this week.", icon: "search" },
      { label: "Summarize", prompt: "Summarize the key takeaways and main points.", icon: "file" },
      { label: "Sources", prompt: "List the source links and references.", icon: "search" },
      { label: "Compare", prompt: "Compare the top options with pros and cons.", icon: "search" },
      { label: "News", prompt: "Search for today's top tech headlines.", icon: "search" },
    ];
  }

  // 4. System & Hardware context
  if (
    lower.includes("cpu") ||
    lower.includes("memory") ||
    lower.includes("battery") ||
    lower.includes("system") ||
    lower.includes("disk") ||
    tools.some((t) => t.name.includes("system"))
  ) {
    return [
      { label: "PC Status", prompt: "Check system CPU, RAM, and disk utilization.", icon: "system" },
      { label: "Apps", prompt: "List active running foreground applications.", icon: "apps" },
      { label: "Battery", prompt: "Check battery health and power plan status.", icon: "system" },
      { label: "Screen", prompt: "Take a screenshot of my current screen and describe it.", icon: "camera" },
      { label: "Clean", prompt: "Check for temporary files to free up disk space.", icon: "system" },
    ];
  }

  // 5. Default Smart Quick Actions
  return [
    { label: "Screen", prompt: "Take a screenshot of my current screen and describe what you see.", icon: "camera" },
    { label: "Downloads", prompt: "Organize my Downloads folder by file type and show me a preview first.", icon: "folder" },
    { label: "Code", prompt: "Open Visual Studio Code in current project", icon: "code" },
    { label: "Search", prompt: "Search the web for top trending open-source AI projects this week.", icon: "search" },
    { label: "PC Status", prompt: "Check my PC performance, memory usage, and running apps.", icon: "system" },
  ];
}

export interface ToolExecution {
  id: string;
  name: string;
  summary: string;
  status: "running" | "done" | "error";
  ok?: boolean;
}

export interface PendingConfirmation {
  actionId: string;
  tier: string;
  summary: string;
  details: string;
  dangerLevel: "medium" | "high";
  timeoutSeconds: number;
  createdAt: number;
}

export type PresenceMode = "presence" | "compact" | "auto";
export type PresenceForm = "eyes" | "eye" | "cobra" | "mini-eye";

export interface MessageItem {
  id: string;
  sender: "user" | "winny" | "system";
  text: string;
  timestamp: number;
  tools?: ToolExecution[];
}

interface WinnyStore {
  // Connection
  status: ConnectionStatus;
  port: number | null;
  token: string | null;
  lastError: string | null;
  pingLatencyMs: number | null;

  // Presence mode (fullscreen eye <-> compact corner)
  presenceMode: PresenceMode;
  presenceAuto: boolean;
  compactForm: PresenceForm;
  cursorPos: { x: number; y: number } | null;

  // Mascot state
  mascotState: MascotState;
  lipSyncAmplitude: number;
  /** 0 = furious, 100 = calm. Shared across windows via localStorage. */
  patience: number;

  // UI state
  isChatOpen: boolean;
  showBubble: boolean;
  screenPosition: "bottom_left" | "bottom_center" | "bottom_right";
  activeTab: "chat" | "apps" | "files" | "web" | "system" | "media" | "tools" | "settings";

  // Confirmation state
  pendingConfirmation: PendingConfirmation | null;

  // Messages & tools
  messages: MessageItem[];
  currentStreamingText: string;
  activeTools: ToolExecution[];
  isAwaitingResponse: boolean;
  activeQuery: string | null;
  suggestedActions: SuggestedAction[];

  // Actions
  setConnectionInfo: (port: number, token: string) => void;
  setStatus: (status: ConnectionStatus) => void;
  setLastError: (error: string | null) => void;
  setPingLatency: (ms: number) => void;
  setMascotState: (state: MascotState) => void;
  setPatience: (value: number) => void;
  setPresence: (mode: PresenceMode, auto?: boolean) => void;
  cycleCompactForm: () => void;
  setCursorPos: (pos: { x: number; y: number } | null) => void;
  setLipSyncAmplitude: (amplitude: number) => void;
  setChatOpen: (open: boolean) => void;
  toggleChat: () => void;
  setShowBubble: (show: boolean) => void;
  setScreenPosition: (pos: "bottom_left" | "bottom_center" | "bottom_right") => void;
  setActiveTab: (tab: "chat" | "apps" | "files" | "web" | "system" | "media" | "tools" | "settings") => void;
  setPendingConfirmation: (conf: PendingConfirmation | null) => void;
  startUserQuery: (text: string) => void;
  setAwaitingResponse: (awaiting: boolean) => void;
  setSuggestedActions: (actions: SuggestedAction[]) => void;
  addMessage: (sender: "user" | "winny" | "system", text: string, tools?: ToolExecution[]) => void;
  appendStreamingText: (chunk: string) => void;
  finishStreamingText: () => void;
  addToolCall: (name: string, summary: string) => void;
  setToolResult: (name: string, ok: boolean, summary: string) => void;
  clearTools: () => void;
  clearMessages: () => void;
}

export const useWinnyStore = create<WinnyStore>((set) => ({
  status: "disconnected",
  port: null,
  token: null,
  lastError: null,
  pingLatencyMs: null,

  presenceMode: "compact",
  presenceAuto: true,
  compactForm: "eyes",
  cursorPos: null,

  mascotState: "idle",
  lipSyncAmplitude: 0.0,
  patience: 85,
  isChatOpen: false,
  showBubble: true,
  screenPosition: "bottom_right",
  activeTab: "chat",
  pendingConfirmation: null,

  messages: [
    {
      id: "intro-msg",
      sender: "winny",
      text: "Prazer, eu sou a Pracinha. Manda a ordem.",
      timestamp: Date.now(),
    },
  ],
  currentStreamingText: "",
  activeTools: [],
  isAwaitingResponse: false,
  activeQuery: null,
  suggestedActions: computeContextualSuggestions(),

  setConnectionInfo: (port, token) => set({ port, token }),
  setStatus: (status) => set({ status }),
  setLastError: (lastError) => set({ lastError }),
  setPingLatency: (pingLatencyMs) => set({ pingLatencyMs }),
  setMascotState: (mascotState) => set({ mascotState }),
  setPatience: (patience) => set({ patience: Math.max(0, Math.min(100, patience)) }),
  setPresence: (presenceMode, auto) =>
    set((state) => ({
      presenceMode,
      presenceAuto: auto !== undefined ? auto : state.presenceAuto,
    })),
  cycleCompactForm: () =>
    set((state) => ({
      compactForm:
        state.compactForm === "eyes"
          ? "cobra"
          : state.compactForm === "cobra"
          ? "mini-eye"
          : state.compactForm === "mini-eye"
          ? "eye"
          : "eyes",
    })),
  setCursorPos: (cursorPos) => set({ cursorPos }),
  setLipSyncAmplitude: (lipSyncAmplitude) =>
    set((state) => {
      let nextMascot = state.mascotState;
      // Immediately clear speaking animation when amplitude drops below threshold
      if (lipSyncAmplitude <= 0.015 && state.mascotState === "speaking") {
        nextMascot = "idle";
      } else if (lipSyncAmplitude > 0.04 && (state.mascotState === "idle" || state.mascotState === "thinking")) {
        nextMascot = "speaking";
      }
      return {
        lipSyncAmplitude,
        mascotState: nextMascot,
      };
    }),
  setChatOpen: (isChatOpen) => set({ isChatOpen }),
  toggleChat: () => set((state) => ({ isChatOpen: !state.isChatOpen })),
  setShowBubble: (showBubble) => set({ showBubble }),
  setScreenPosition: (screenPosition) => set({ screenPosition }),
  setActiveTab: (activeTab) => set({ activeTab }),
  setPendingConfirmation: (pendingConfirmation) => set({ pendingConfirmation }),
  setAwaitingResponse: (isAwaitingResponse) => set({ isAwaitingResponse }),
  setSuggestedActions: (suggestedActions) => set({ suggestedActions }),

  startUserQuery: (text) =>
    set((state) => ({
      messages: [
        ...state.messages,
        {
          id: `${Date.now()}-${Math.random().toString(36).substring(2, 7)}`,
          sender: "user",
          text,
          timestamp: Date.now(),
        },
      ],
      activeQuery: text,
      isAwaitingResponse: true,
      currentStreamingText: "",
      mascotState: "thinking",
      showBubble: true,
    })),

  addMessage: (sender, text, tools) =>
    set((state) => ({
      messages: [
        ...state.messages,
        {
          id: `${Date.now()}-${Math.random().toString(36).substring(2, 7)}`,
          sender,
          text,
          timestamp: Date.now(),
          tools,
        },
      ],
    })),

  appendStreamingText: (chunk) =>
    set((state) => ({
      currentStreamingText: state.currentStreamingText + chunk,
      isAwaitingResponse: false,
      showBubble: true,
    })),

  finishStreamingText: () =>
    set((state) => {
      const nextMascot =
        state.mascotState === "thinking" || state.mascotState === "working"
          ? "idle"
          : state.mascotState;

      if (!state.currentStreamingText && state.activeTools.length === 0) {
        return {
          ...state,
          isAwaitingResponse: false,
          activeQuery: null,
          mascotState: nextMascot,
        };
      }
      const newMsgText = state.currentStreamingText || "Completed action.";
      const newMsg: MessageItem = {
        id: `${Date.now()}-${Math.random().toString(36).substring(2, 7)}`,
        sender: "winny",
        text: newMsgText,
        timestamp: Date.now(),
        tools: state.activeTools.length > 0 ? [...state.activeTools] : undefined,
      };
      const newSuggestions = computeContextualSuggestions(newMsgText, state.activeTools);
      return {
        messages: [...state.messages, newMsg],
        currentStreamingText: "",
        activeTools: [],
        isAwaitingResponse: false,
        activeQuery: null,
        suggestedActions: newSuggestions,
        mascotState: nextMascot,
      };
    }),

  addToolCall: (name, summary) =>
    set((state) => ({
      activeTools: [
        ...state.activeTools.filter((t) => t.name !== name),
        {
          id: `${Date.now()}-${name}`,
          name,
          summary,
          status: "running",
        },
      ],
    })),

  setToolResult: (name, ok, summary) =>
    set((state) => ({
      activeTools: state.activeTools.map((t) =>
        t.name === name
          ? { ...t, ok, summary, status: ok ? "done" : "error" }
          : t
      ),
    })),

  clearTools: () => set({ activeTools: [] }),

  clearMessages: () => set({ messages: [], currentStreamingText: "", activeTools: [] }),
}));
