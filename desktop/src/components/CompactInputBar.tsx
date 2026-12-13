import React, { useState, useRef, useEffect } from "react";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";
import { useWinnyStore } from "../store/winnyStore";
import { wsClient } from "../ws/client";
import { cn } from "@/lib/utils";
import {
  Mic,
  MicOff,
  Send,
  X,
  MessageSquare,
  Code,
  FolderArchive,
  FileText,
  Search,
  Camera,
  Terminal,
  Cpu,
  Layers,
  Sparkles,
} from "lucide-react";

gsap.registerPlugin(useGSAP);

interface CompactInputBarProps {
  isOpen: boolean;
  onClose: () => void;
  onToggleMessageBox?: () => void;
  isMessageBoxOpen?: boolean;
}

const getActionIcon = (iconName?: string) => {
  switch (iconName) {
    case "code":
      return Code;
    case "folder":
      return FolderArchive;
    case "file":
      return FileText;
    case "search":
      return Search;
    case "camera":
      return Camera;
    case "terminal":
      return Terminal;
    case "system":
      return Cpu;
    case "apps":
      return Layers;
    case "sparkles":
    default:
      return Sparkles;
  }
};

export const CompactInputBar: React.FC<CompactInputBarProps> = ({
  isOpen,
  onClose,
  onToggleMessageBox,
  isMessageBoxOpen,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const [inputVal, setInputVal] = useState("");
  const [isMicActive, setIsMicActive] = useState(false);

  const { mascotState, setMascotState, suggestedActions } = useWinnyStore();

  // Focus input automatically when opened
  useEffect(() => {
    if (isOpen) {
      setTimeout(() => inputRef.current?.focus(), 50);
    }
  }, [isOpen]);

  // Sync mic state with mascot listening state
  useEffect(() => {
    if (mascotState === "listening") {
      setIsMicActive(true);
    } else if (
      mascotState === "idle" ||
      mascotState === "thinking" ||
      mascotState === "speaking" ||
      mascotState === "working"
    ) {
      setIsMicActive(false);
    }
  }, [mascotState]);

  // GSAP animation for smooth expand/collapse
  useGSAP(
    () => {
      if (!containerRef.current) return;
      if (isOpen) {
        gsap.fromTo(
          containerRef.current,
          { opacity: 0, y: 10, scale: 0.95 },
          {
            opacity: 1,
            y: 0,
            scale: 1,
            duration: 0.24,
            ease: "back.out(1.5)",
          }
        );
      }
    },
    {
      dependencies: [isOpen],
      scope: containerRef,
    }
  );

  const handleSubmit = (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const text = inputVal.trim();
    if (!text) return;
    wsClient.sendUserText(text);
    setInputVal("");
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    } else if (e.key === "Escape") {
      onClose();
    }
  };

  const handleMicToggle = () => {
    if (isMicActive) {
      wsClient.sendVoicePttRelease();
      setIsMicActive(false);
      setMascotState("idle");
    } else {
      wsClient.sendVoicePttPress();
      setIsMicActive(true);
      setMascotState("listening");
    }
  };

  const handleQuickAction = (promptText: string) => {
    wsClient.sendUserText(promptText);
  };

  if (!isOpen) return null;

  return (
    <div
      ref={containerRef}
      className="w-full max-w-[396px] bg-[#2A242F]/96 backdrop-blur-xl border border-[#443B4B] rounded-2xl px-2.5 pt-2 pb-2.5 shadow-[0_12px_36px_rgba(15,12,18,0.75)] flex flex-col gap-2 select-none text-left z-40 transition-all duration-200"
    >
      {/* Input Row */}
      <form onSubmit={handleSubmit} className="flex items-center gap-1.5">
        <input
          ref={inputRef}
          type="text"
          value={inputVal}
          onChange={(e) => setInputVal(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Fale ou digite um comando..."
          className="flex-1 h-8 bg-[#1E1A22] focus:bg-[#231C28] border border-[#443B4B] focus:border-[#F4963C] focus:outline-none rounded-xl px-2.5 text-xs text-[#F1E9F3] placeholder:text-[#7E7484] transition-colors font-medium"
        />

        {/* Check/Toggle Message Box Button */}
        {onToggleMessageBox && (
          <button
            type="button"
            onClick={onToggleMessageBox}
            title={isMessageBoxOpen ? "Collapse message box" : "Ver mensagem da Pracinha"}
            className={cn(
              "size-8 rounded-xl border flex items-center justify-center cursor-pointer transition-all shrink-0",
              isMessageBoxOpen
                ? "bg-[#F4963C]/18 border-[#F4963C]/50 text-[#F4963C]"
                : "bg-transparent border-transparent hover:bg-white/[0.06] text-[#B8AEBC] hover:text-[#F1E9F3]"
            )}
          >
            <MessageSquare className="size-3.5" />
          </button>
        )}

        {/* Subtle Voice Mic Button */}
        <button
          type="button"
          onClick={handleMicToggle}
          title={isMicActive ? "Stop listening" : "Click to speak"}
          className={cn(
            "size-8 rounded-xl border flex items-center justify-center cursor-pointer transition-all shrink-0",
            isMicActive
              ? "bg-[#43D78B]/20 border-[#43D78B]/50 text-[#43D78B] voice-active-pulse"
              : "bg-transparent border-transparent hover:bg-white/[0.06] text-[#B8AEBC] hover:text-[#F1E9F3]"
          )}
        >
          {isMicActive ? <MicOff className="size-3.5" /> : <Mic className="size-3.5" />}
        </button>

        {/* Send Button */}
        <button
          type="submit"
          disabled={!inputVal.trim()}
          className={cn(
            "size-8 rounded-xl flex items-center justify-center transition-all shrink-0 cursor-pointer shadow-xs font-bold",
            inputVal.trim()
              ? "bg-[#F4963C] hover:bg-[#FFA94D] text-[#1E1A22]"
              : "text-[#7E7484] bg-white/[0.04] cursor-not-allowed opacity-50"
          )}
          title="Send (Enter)"
        >
          <Send className="size-3.5" />
        </button>

        {/* Close / Collapse Button */}
        <button
          type="button"
          onClick={onClose}
          className="size-8 rounded-xl text-[#7E7484] hover:text-[#F1E9F3] hover:bg-white/[0.06] flex items-center justify-center cursor-pointer transition-colors shrink-0"
          title="Close (Esc)"
        >
          <X className="size-3.5" />
        </button>
      </form>

      {/* Dynamic Context-Aware Quick Action Chips Row - Perfectly distributed with no cut-off */}
      <div className="flex items-center justify-between gap-1 pt-1.5 border-t border-[#443B4B]/80">
        {(suggestedActions && suggestedActions.length > 0
          ? suggestedActions.slice(0, 5)
          : [
              { label: "Screen", icon: "camera", prompt: "Take a screenshot of my current screen and describe what you see." },
              { label: "Downloads", icon: "folder", prompt: "Organize my Downloads folder by file type and show me a preview first." },
              { label: "Code", icon: "code", prompt: "Open Visual Studio Code in current project" },
              { label: "Search", icon: "search", prompt: "Search the web for top trending open-source AI projects this week." },
              { label: "PC Status", icon: "system", prompt: "Check my PC performance and active apps." },
            ]
        ).map((chip, idx) => {
          const Icon = getActionIcon(chip.icon);
          return (
            <button
              key={`${chip.label}-${idx}`}
              type="button"
              onClick={() => handleQuickAction(chip.prompt)}
              title={chip.prompt}
              className="flex-1 py-1 px-1 rounded-lg bg-[#352D3C] hover:bg-[#443B4B] active:scale-[0.97] text-[#F1E9F3] hover:text-white text-[10px] font-medium flex items-center justify-center gap-1 cursor-pointer transition-all whitespace-nowrap border border-[#443B4B] shadow-xs"
            >
              <Icon className="size-2.5 text-[#F4963C] shrink-0" />
              <span className="truncate">{chip.label}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
};
