import React, { useRef } from "react";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";
import { useWinnyStore } from "../store/winnyStore";
import { wsClient } from "../ws/client";
import { WINNY_SPRITES } from "../assets/sprites";
import { ChevronRight, ShieldAlert, Clock, Check, Loader2 } from "lucide-react";

gsap.registerPlugin(useGSAP);

interface MinimalMessageBoxProps {
  isVisible: boolean;
  onDismiss: () => void;
  onCollapse?: () => void;
  onQuickAction?: (prompt: string) => void;
  onBoxClick?: () => void;
}

export const MinimalMessageBox: React.FC<MinimalMessageBoxProps> = ({
  isVisible,
  onDismiss,
  onCollapse,
  onQuickAction,
  onBoxClick,
}) => {
  const boxRef = useRef<HTMLDivElement>(null);

  const {
    messages,
    currentStreamingText,
    activeTools,
    mascotState,
    pendingConfirmation,
    isAwaitingResponse,
    activeQuery,
  } = useWinnyStore();

  // Smooth GSAP expand and collapse animation (sliding to/from Winny on the right)
  useGSAP(
    () => {
      if (!boxRef.current) return;
      if (isVisible) {
        gsap.to(boxRef.current, {
          opacity: 1,
          scale: 1,
          x: 0,
          duration: 0.28,
          ease: "back.out(1.5)",
          display: "flex",
          pointerEvents: "auto",
          overwrite: "auto",
        });
      } else {
        gsap.to(boxRef.current, {
          opacity: 0,
          scale: 0.86,
          x: 22,
          duration: 0.22,
          ease: "power2.in",
          display: "none",
          pointerEvents: "none",
          overwrite: "auto",
        });
      }
    },
    {
      dependencies: [isVisible],
      scope: boxRef,
    }
  );

  // Active running tool
  const runningTool = activeTools.find((t) => t.status === "running");

  // Latest assistant message
  const lastWinnyMsg = [...messages].reverse().find((m) => m.sender === "winny");

  // Formatted content to display
  const isStreaming = !!currentStreamingText;
  const isWorking = mascotState === "working" || !!runningTool;
  const isThinking = mascotState === "thinking";
  const isListening = mascotState === "listening";

  // Determine current status badge
  let statusBadge: string | null = null;
  if (runningTool) {
    statusBadge = `Running: ${runningTool.name.replace(/_/g, " ")}`;
  } else if (isWorking) {
    statusBadge = "Working...";
  } else if (isThinking) {
    statusBadge = "Thinking...";
  } else if (isListening) {
    statusBadge = "Listening...";
  }

  // Text content
  const displayText = isStreaming
    ? currentStreamingText
    : lastWinnyMsg
    ? lastWinnyMsg.text
    : "Manda a ordem, eu executo.";

  // Downloads card detection
  const isDownloadsMsg =
    displayText.toLowerCase().includes("downloads") &&
    (displayText.toLowerCase().includes("organize") ||
      displayText.toLowerCase().includes("found") ||
      displayText.toLowerCase().includes("files") ||
      lastWinnyMsg?.tools?.some((t) => t.name === "organize_downloads"));

  // Completed message detection
  const isCompletedMsg =
    displayText.toLowerCase().includes("all done") &&
    displayText.toLowerCase().includes("open");

  const handleAction = (promptText: string) => {
    if (onQuickAction) {
      onQuickAction(promptText);
    } else {
      wsClient.sendUserText(promptText);
    }
  };

  const handleCollapseClick = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (onCollapse) {
      onCollapse();
    } else {
      onDismiss();
    }
  };

  const handleContainerClick = (e: React.MouseEvent<HTMLDivElement>) => {
    // If the click is on an interactive element, let it handle its own event
    const target = e.target as HTMLElement;
    if (
      target.closest("button") ||
      target.closest("a") ||
      target.closest("input") ||
      target.closest("textarea")
    ) {
      return;
    }

    // Otherwise, clicking the message box collapses it!
    if (onBoxClick) {
      onBoxClick();
    } else if (onCollapse) {
      onCollapse();
    } else {
      onDismiss();
    }
  };

  return (
    <div
      ref={boxRef}
      onClick={handleContainerClick}
      data-pracinha-interactive
      title="Click to collapse message"
      style={{
        opacity: isVisible ? 1 : 0,
        transform: isVisible
          ? "scale(1) translate(0px, 0)"
          : "scale(0.86) translate(22px, 0)",
        display: isVisible ? "flex" : "none",
        pointerEvents: isVisible ? "auto" : "none",
      }}
      className="relative max-w-[258px] w-[258px] bg-[#2A242F]/96 backdrop-blur-xl border border-[#443B4B] shadow-[0_12px_32px_rgba(15,12,18,0.65)] hover:shadow-[0_14px_36px_rgba(15,12,18,0.8)] rounded-2xl rounded-br-xs p-3.5 flex flex-col gap-2 select-none text-left z-30 transition-shadow duration-200 mb-2 cursor-pointer group/msgbox"
    >
      {/* Speech bubble tail pointing right towards Winny */}
      <div className="absolute bottom-5 -right-1.5 w-0 h-0 border-t-[5px] border-t-transparent border-b-[5px] border-b-transparent border-l-[7px] border-l-[#2A242F]" />

      {/* Top Header Row: Status badge & Collapse button */}
      <div className="flex items-center justify-between gap-1.5">
        <div className="flex items-center gap-1.5 text-[10.5px] font-semibold text-[#B8AEBC]">
          {isAwaitingResponse || isThinking ? (
            <span className="flex items-center gap-1.5 text-[#FFC45B]">
              <Loader2 className="size-3 animate-spin text-[#F4963C]" />
              <span className="font-semibold text-[#FFC45B]">Thinking...</span>
            </span>
          ) : isWorking ? (
            <span className="flex items-center gap-1 text-[#38BDF8]">
              <Loader2 className="size-2.5 animate-spin" />
              <span>{statusBadge || "Working..."}</span>
            </span>
          ) : isListening ? (
            <span className="flex items-center gap-1 text-[#34D399]">
              <span className="size-1.5 rounded-full bg-[#34D399] voice-active-pulse" />
              <span>Listening...</span>
            </span>
          ) : (
            <span className="flex items-center gap-1.5 text-[#E2E8F0]">
              <img
                src={WINNY_SPRITES.expressions[0]}
                alt=""
                className="size-4 object-contain shrink-0"
                style={{ imageRendering: "pixelated" }}
              />
              <span className="font-semibold text-[#F1E9F3]">Pracinha</span>
            </span>
          )}
        </div>

        {/* Collapse button (chevron pointing toward Winny) */}
        <button
          type="button"
          onClick={handleCollapseClick}
          className="size-5 rounded-full text-[#7E7484] hover:text-[#F1E9F3] hover:bg-white/[0.08] flex items-center justify-center cursor-pointer transition-colors"
          title="Collapse (Click to collapse)"
        >
          <ChevronRight className="size-3.5 group-hover/msgbox:translate-x-0.5 transition-transform" />
        </button>
      </div>

      {/* Tier 2 Sensitive Confirmation Alert */}
      {pendingConfirmation && (
        <div
          onClick={(e) => e.stopPropagation()}
          className="bg-[#FEF3C7] border border-[#F59E0B]/50 rounded-xl p-2.5 flex flex-col gap-1.5 text-xs text-[#92400E] cursor-default"
        >
          <div className="flex items-center justify-between text-[#B45309] font-bold text-[10.5px]">
            <span className="flex items-center gap-1">
              <ShieldAlert className="size-3" />
              Approval Required
            </span>
            <span className="font-mono flex items-center gap-0.5 text-[10px] text-[#92400E]">
              <Clock className="size-2.5" />
              {pendingConfirmation.timeoutSeconds}s
            </span>
          </div>
          <p className="text-[11px] leading-snug text-[#78350F] font-medium">
            {pendingConfirmation.summary}
          </p>
          <div className="flex gap-1.5 pt-1">
            <button
              onClick={() =>
                wsClient.sendConfirmResponse(
                  pendingConfirmation.actionId,
                  true
                )
              }
              className="flex-1 bg-[#10B981] hover:bg-[#059669] text-white font-semibold h-6 rounded-lg text-[10.5px] cursor-pointer transition-colors shadow-sm"
            >
              Allow
            </button>
            <button
              onClick={() =>
                wsClient.sendConfirmResponse(
                  pendingConfirmation.actionId,
                  false
                )
              }
              className="flex-1 bg-white hover:bg-[#F3F4F6] text-[#475569] border border-black/[0.08] h-6 rounded-lg text-[10.5px] cursor-pointer transition-colors"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Main Message Text / Thinking Loader */}
      {isAwaitingResponse ? (
        <div className="flex flex-col gap-2.5 py-1">
          {activeQuery && (
            <div className="bg-[#1E1A22]/90 border border-[#443B4B] rounded-xl px-2.5 py-2 text-[11px] text-[#B8AEBC] flex items-start gap-1.5 shadow-inner">
              <span className="text-[#F4963C] font-bold shrink-0">Ask:</span>
              <span className="line-clamp-2 break-words text-[#F1E9F3] font-medium">{activeQuery}</span>
            </div>
          )}
          <div className="flex items-center gap-2 px-1">
            <div className="flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-[#F4963C] animate-pulse" />
              <span className="size-2 rounded-full bg-[#FFC45B] animate-pulse [animation-delay:200ms]" />
              <span className="size-2 rounded-full bg-[#F4963C] animate-pulse [animation-delay:400ms]" />
            </div>
            <span className="text-[11px] text-[#FFC45B] font-semibold tracking-wide">
              Pracinha está pensando...
            </span>
          </div>
        </div>
      ) : (
        <div className="text-[12px] text-[#F1E9F3] leading-relaxed max-h-[190px] overflow-y-auto no-scrollbar pr-0.5 font-medium">
          <p className="whitespace-pre-line">{displayText}</p>
          {isStreaming && (
            <span className="inline-block w-1.5 h-3 ml-1 bg-[#F4963C] animate-pulse" />
          )}
        </div>
      )}

      {/* Minimalist Downloads Action Card */}
      {isDownloadsMsg && !isStreaming && !isAwaitingResponse && (
        <div
          onClick={(e) => e.stopPropagation()}
          className="bg-[#1E1A22]/90 border border-[#443B4B] rounded-xl p-2 flex items-center justify-between gap-1.5 text-[#F1E9F3] text-[10.5px] cursor-default"
        >
          <span className="text-[#B8AEBC] font-medium">Downloads Folder</span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => handleAction("Preview organized downloads without moving")}
              className="px-2.5 py-1 rounded-lg bg-[#352D3C] hover:bg-[#443B4B] text-[#F1E9F3] text-[10px] font-semibold cursor-pointer transition-colors shadow-xs"
            >
              Preview
            </button>
            <button
              type="button"
              onClick={() =>
                handleAction("Apply the organization to my Downloads folder now")
              }
              className="px-3 py-1 rounded-lg bg-[#F4963C] hover:bg-[#FFA94D] text-[#1E1A22] text-[10px] font-semibold cursor-pointer transition-colors shadow-xs"
            >
              Organize
            </button>
          </div>
        </div>
      )}

      {/* Completion Action Button */}
      {isCompletedMsg && !isStreaming && !isAwaitingResponse && (
        <div className="pt-0.5" onClick={(e) => e.stopPropagation()}>
          <button
            type="button"
            onClick={() => handleAction("Open Downloads folder in File Explorer")}
            className="px-3 py-1 rounded-lg bg-[#F4963C] hover:bg-[#FFA94D] text-[#1E1A22] text-[10px] font-semibold cursor-pointer transition-colors shadow-xs"
          >
            Open Downloads Folder
          </button>
        </div>
      )}

      {/* Executed Tools Subtle Footer Tag */}
      {lastWinnyMsg?.tools && lastWinnyMsg.tools.length > 0 && !isStreaming && !isAwaitingResponse && (
        <div className="flex flex-wrap gap-1 pt-0.5 border-t border-[#443B4B]">
          {lastWinnyMsg.tools.map((t, idx) => (
            <span
              key={idx}
              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[9.5px] text-[#B8AEBC] bg-[#1E1A22] border border-[#443B4B]"
            >
              <Check className="size-2.5 text-[#43D78B]" />
              <span>{t.summary || t.name.replace(/_/g, " ")}</span>
            </span>
          ))}
        </div>
      )}
    </div>
  );
};
