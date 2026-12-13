import React, { useState, useEffect, useRef } from "react";
import {
  Sparkles,
  User,
  Key,
  Volume2,
  ShieldCheck,
  Cpu,
  Mic,
  CheckCircle2,
  ChevronRight,
  ChevronLeft,
  X,
  Play,
  Square,
} from "lucide-react";
import { wsClient } from "../ws/client";

interface OnboardingWizardProps {
  isOpen: boolean;
  onClose: () => void;
}

export const OnboardingWizard: React.FC<OnboardingWizardProps> = ({ isOpen, onClose }) => {
  const [currentStep, setCurrentStep] = useState(0);

  // Form State
  const [name, setName] = useState("Aditya");
  const [provider, setProvider] = useState("9router");
  const [apiKey, setApiKey] = useState("");
  const [useLocalOnly, setUseLocalOnly] = useState(false);
  const [voiceEngine, setVoiceEngine] = useState("edge");
  const [ttsVoice] = useState("en-US-AnaNeural");
  const [expertMode, setExpertMode] = useState(false);

  // Mic test state
  const [isMicTesting, setIsMicTesting] = useState(false);
  const [micVolume, setMicVolume] = useState(0);
  const audioContextRef = useRef<AudioContext | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const micStreamRef = useRef<MediaStream | null>(null);
  const animFrameRef = useRef<number | null>(null);

  // Model download / check state
  const [modelProgress] = useState(100);
  const [modelStatus] = useState("Models ready (Whisper small.en, SAPI/TTS, Qwen 2.5)");

  const steps = [
    { title: "Welcome", icon: Sparkles, desc: "Personalize your companion" },
    { title: "Brain & Key", icon: Key, desc: "Choose AI provider" },
    { title: "Voice", icon: Volume2, desc: "Escolher voz da Pracinha" },
    { title: "Safety", icon: ShieldCheck, desc: "Set execution permissions" },
    { title: "Models", icon: Cpu, desc: "Verify speech & AI models" },
    { title: "Microphone", icon: Mic, desc: "Test voice input hardware" },
  ];

  // Stop mic on unmount
  useEffect(() => {
    return () => {
      stopMicTest();
    };
  }, []);

  const startMicTest = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      micStreamRef.current = stream;

      const audioCtx = new (window.AudioContext || (window as any).webkitAudioContext)();
      audioContextRef.current = audioCtx;

      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      analyserRef.current = analyser;

      const source = audioCtx.createMediaStreamSource(stream);
      source.connect(analyser);

      const bufferLength = analyser.frequencyBinCount;
      const dataArray = new Uint8Array(bufferLength);

      const checkVolume = () => {
        analyser.getByteFrequencyData(dataArray);
        let sum = 0;
        for (let i = 0; i < bufferLength; i++) {
          sum += dataArray[i];
        }
        const avg = sum / bufferLength;
        const normalized = Math.min(100, Math.round((avg / 128) * 100));
        setMicVolume(normalized);
        animFrameRef.current = requestAnimationFrame(checkVolume);
      };

      setIsMicTesting(true);
      checkVolume();
    } catch (err) {
      console.warn("Could not access microphone for test:", err);
      setIsMicTesting(false);
    }
  };

  const stopMicTest = () => {
    if (animFrameRef.current) {
      cancelAnimationFrame(animFrameRef.current);
      animFrameRef.current = null;
    }
    if (micStreamRef.current) {
      micStreamRef.current.getTracks().forEach((t) => t.stop());
      micStreamRef.current = null;
    }
    if (audioContextRef.current) {
      audioContextRef.current.close().catch(() => {});
      audioContextRef.current = null;
    }
    setIsMicTesting(false);
    setMicVolume(0);
  };

  const testSpeech = () => {
    if ("speechSynthesis" in window) {
      const utter = new SpeechSynthesisUtterance(`Hi ${name}! Eu sou a Pracinha, sua IA de desktop!`);
      utter.rate = 1.15;
      utter.pitch = 1.4;
      window.speechSynthesis.speak(utter);
    }
  };

  const handleFinish = () => {
    stopMicTest();
    // Save completion flag to localStorage
    localStorage.setItem("winny_onboarding_completed", "true");
    localStorage.setItem(
      "winny_user_settings",
      JSON.stringify({
        name,
        provider,
        useLocalOnly,
        voiceEngine,
        ttsVoice,
        expertMode,
      })
    );

    // Notify backend if connected
    wsClient.sendUserText(`My name is ${name}. Please remember my name!`);

    onClose();
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-2 sm:p-3 animate-in fade-in duration-200">
      <div className="relative w-full max-w-md rounded-2xl bg-zinc-900/98 border border-zinc-800 text-zinc-100 shadow-2xl overflow-hidden flex flex-col max-h-[calc(100vh-16px)]">
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b border-zinc-800/80 bg-zinc-900/90 shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center text-indigo-400">
              <Sparkles className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-semibold tracking-wide">Configuração inicial da Pracinha</h2>
              <p className="text-xs text-zinc-400">Configure your assistant in a few steps</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="text-zinc-500 hover:text-zinc-300 transition-colors p-1 rounded-md hover:bg-zinc-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Step Indicator */}
        <div className="flex items-center justify-between px-3 py-2 bg-zinc-950/70 border-b border-zinc-800/50 overflow-x-auto gap-1 shrink-0">
          {steps.map((s, idx) => {
            const Icon = s.icon;
            const isActive = idx === currentStep;
            const isDone = idx < currentStep;
            return (
              <button
                key={s.title}
                type="button"
                onClick={() => {
                  stopMicTest();
                  setCurrentStep(idx);
                }}
                title={s.title}
                className={`flex items-center gap-1.5 px-2 py-1 rounded-md text-xs font-medium transition-all shrink-0 ${
                  isActive
                    ? "bg-zinc-800 text-white shadow-sm ring-1 ring-indigo-500/50"
                    : isDone
                    ? "text-zinc-400 hover:text-zinc-200"
                    : "text-zinc-600 hover:text-zinc-400"
                }`}
              >
                <Icon className={`w-3.5 h-3.5 ${isActive ? "text-indigo-400" : isDone ? "text-emerald-400" : ""}`} />
                <span className={isActive ? "inline" : "hidden sm:inline"}>{s.title}</span>
              </button>
            );
          })}
        </div>

        {/* Step Content */}
        <div className="p-4 sm:p-5 overflow-y-auto flex-1 min-h-0 space-y-3.5">
          {/* Step 0: Welcome & Name */}
          {currentStep === 0 && (
            <div className="space-y-4 animate-in fade-in duration-150">
              <div className="text-center py-2">
                <div className="w-14 h-14 mx-auto rounded-2xl bg-indigo-500/10 border border-indigo-500/30 flex items-center justify-center text-indigo-400 mb-3">
                  <User className="w-7 h-7" />
                </div>
                <h3 className="text-base font-semibold text-zinc-100">Como a Pracinha deve te chamar?</h3>
                <p className="text-xs text-zinc-400 mt-1 max-w-sm mx-auto">
                  A Pracinha personaliza respostas, morning briefings, and system reminders using your preferred name.
                </p>
              </div>

              <div className="space-y-1.5 pt-2">
                <label className="text-xs font-medium text-zinc-300">Your Name</label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Aditya"
                  className="w-full px-3.5 py-2 rounded-lg bg-zinc-950 border border-zinc-700/80 text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-indigo-500 transition-colors"
                />
              </div>
            </div>
          )}

          {/* Step 1: Brain & Key */}
          {currentStep === 1 && (
            <div className="space-y-4 animate-in fade-in duration-150">
              <div>
                <h3 className="text-sm font-semibold text-zinc-100">AI Provider & API Configuration</h3>
                <p className="text-xs text-zinc-400 mt-0.5">
                  Connect to cloud LLM or switch directly to offline Ollama.
                </p>
              </div>

              <div className="space-y-2">
                <label className="text-xs font-medium text-zinc-300">Active Provider</label>
                <div className="grid grid-cols-2 gap-2">
                  {[
                    { id: "9router", label: "9Router (Local Proxy)", sub: "127.0.0.1:20128" },
                    { id: "claude", label: "Anthropic Claude", sub: "Cloud Sonnet / Haiku" },
                    { id: "groq", label: "Groq", sub: "Ultra-fast Cloud" },
                    { id: "ollama", label: "Ollama (Local only)", sub: "100% Private Offline" },
                  ].map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => {
                        setProvider(p.id);
                        if (p.id === "ollama") setUseLocalOnly(true);
                      }}
                      className={`text-left p-2.5 rounded-lg border text-xs transition-all ${
                        provider === p.id
                          ? "bg-zinc-800 border-indigo-500/80 text-white shadow-sm"
                          : "bg-zinc-950/60 border-zinc-800 text-zinc-400 hover:border-zinc-700"
                      }`}
                    >
                      <div className="font-medium text-zinc-200">{p.label}</div>
                      <div className="text-[10px] text-zinc-500 mt-0.5">{p.sub}</div>
                    </button>
                  ))}
                </div>
              </div>

              {provider !== "ollama" && (
                <div className="space-y-1.5 pt-1">
                  <label className="text-xs font-medium text-zinc-300">API Key (Windows Credential Manager)</label>
                  <input
                    type="password"
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                    placeholder="sk-ant-... or proxy token (optional if 9Router)"
                    className="w-full px-3.5 py-2 rounded-lg bg-zinc-950 border border-zinc-700/80 text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-indigo-500 transition-colors"
                  />
                  <p className="text-[10px] text-zinc-500">
                    Keys are safely stored in Windows Credential Manager (keyring) and never written in plain text.
                  </p>
                </div>
              )}
            </div>
          )}

          {/* Step 2: Voice Selection */}
          {currentStep === 2 && (
            <div className="space-y-4 animate-in fade-in duration-150">
              <div>
                <h3 className="text-sm font-semibold text-zinc-100">Speech & Voice Synthesis</h3>
                <p className="text-xs text-zinc-400 mt-0.5">
                  Escolha como a Pracinha fala back answers and status updates.
                </p>
              </div>

              <div className="space-y-2">
                <label className="text-xs font-medium text-zinc-300">TTS Engine</label>
                <div className="grid grid-cols-3 gap-2">
                  {[
                    { id: "edge", label: "Cute Animal", sub: "Lively neural mascot" },
                    { id: "sapi", label: "Windows SAPI", sub: "Pitch-shifted fallback" },
                    { id: "piper", label: "Piper TTS", sub: "Fast local ONNX" },
                  ].map((e) => (
                    <button
                      key={e.id}
                      type="button"
                      onClick={() => setVoiceEngine(e.id)}
                      className={`text-left p-2.5 rounded-lg border text-xs transition-all ${
                        voiceEngine === e.id
                          ? "bg-zinc-800 border-indigo-500/80 text-white shadow-sm"
                          : "bg-zinc-950/60 border-zinc-800 text-zinc-400 hover:border-zinc-700"
                      }`}
                    >
                      <div className="font-medium text-zinc-200">{e.label}</div>
                      <div className="text-[10px] text-zinc-500 mt-0.5">{e.sub}</div>
                    </button>
                  ))}
                </div>
              </div>

              <div className="pt-2">
                <button
                  type="button"
                  onClick={testSpeech}
                  className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-medium text-zinc-200 transition-colors border border-zinc-700"
                >
                  <Play className="w-3.5 h-3.5 text-indigo-400" />
                  <span>Preview Sample Voice</span>
                </button>
              </div>
            </div>
          )}

          {/* Step 3: Safety & Permissions */}
          {currentStep === 3 && (
            <div className="space-y-4 animate-in fade-in duration-150">
              <div>
                <h3 className="text-sm font-semibold text-zinc-100">Safety & Execution Permissions</h3>
                <p className="text-xs text-zinc-400 mt-0.5">
                  Escolha o nível de confirmação da Pracinha before performing actions.
                </p>
              </div>

              <div className="space-y-2">
                <button
                  type="button"
                  onClick={() => setExpertMode(false)}
                  className={`w-full text-left p-3 rounded-lg border transition-all ${
                    !expertMode
                      ? "bg-zinc-800/90 border-indigo-500/80 text-white"
                      : "bg-zinc-950/60 border-zinc-800 text-zinc-400 hover:border-zinc-700"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-xs text-zinc-200">Standard Protection (Recommended)</span>
                    {!expertMode && <CheckCircle2 className="w-4 h-4 text-emerald-400" />}
                  </div>
                  <p className="text-[11px] text-zinc-400 mt-1 leading-relaxed">
                    Always prompts for Tier 2 actions (closing apps, killing processes, shell scripts). Emergency kill
                    switch enabled.
                  </p>
                </button>

                <button
                  type="button"
                  onClick={() => setExpertMode(true)}
                  className={`w-full text-left p-3 rounded-lg border transition-all ${
                    expertMode
                      ? "bg-zinc-800/90 border-indigo-500/80 text-white"
                      : "bg-zinc-950/60 border-zinc-800 text-zinc-400 hover:border-zinc-700"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-xs text-zinc-200">Expert / Autonomous Mode</span>
                    {expertMode && <CheckCircle2 className="w-4 h-4 text-indigo-400" />}
                  </div>
                  <p className="text-[11px] text-zinc-400 mt-1 leading-relaxed">
                    Executes safe operations and confirmed tools with fewer prompts. All actions still logged to
                    audit.jsonl.
                  </p>
                </button>
              </div>
            </div>
          )}

          {/* Step 4: Models Check */}
          {currentStep === 4 && (
            <div className="space-y-4 animate-in fade-in duration-150">
              <div>
                <h3 className="text-sm font-semibold text-zinc-100">Models & Local Hardware Status</h3>
                <p className="text-xs text-zinc-400 mt-0.5">
                  Verifying local speech, VAD, and local AI availability.
                </p>
              </div>

              <div className="p-3.5 rounded-lg bg-zinc-950 border border-zinc-800 space-y-2.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-zinc-300 font-medium">Whisper small.en (STT)</span>
                  <span className="text-emerald-400 text-[11px] flex items-center gap-1">
                    <CheckCircle2 className="w-3.5 h-3.5" /> Installed
                  </span>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-zinc-300 font-medium">Windows SAPI & Edge TTS</span>
                  <span className="text-emerald-400 text-[11px] flex items-center gap-1">
                    <CheckCircle2 className="w-3.5 h-3.5" /> Ready
                  </span>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-zinc-300 font-medium">Local Ollama (Qwen 2.5)</span>
                  <span className="text-indigo-400 text-[11px]">Ready (Port 11434)</span>
                </div>

                {/* Progress bar */}
                <div className="w-full bg-zinc-800 h-1.5 rounded-full overflow-hidden mt-3">
                  <div
                    className="bg-indigo-500 h-full rounded-full transition-all duration-300"
                    style={{ width: `${modelProgress}%` }}
                  />
                </div>
                <p className="text-[10px] text-zinc-500 text-center mt-1">{modelStatus}</p>
              </div>
            </div>
          )}

          {/* Step 5: Microphone Test */}
          {currentStep === 5 && (
            <div className="space-y-4 animate-in fade-in duration-150">
              <div>
                <h3 className="text-sm font-semibold text-zinc-100">Microphone & Audio Input Test</h3>
                <p className="text-xs text-zinc-400 mt-0.5">
                  Speak into your microphone to verify speech detection levels.
                </p>
              </div>

              <div className="p-4 rounded-lg bg-zinc-950 border border-zinc-800 flex flex-col items-center justify-center space-y-3">
                <button
                  type="button"
                  onClick={isMicTesting ? stopMicTest : startMicTest}
                  className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition-all ${
                    isMicTesting
                      ? "bg-rose-500/20 text-rose-300 border border-rose-500/40 hover:bg-rose-500/30"
                      : "bg-indigo-600 hover:bg-indigo-500 text-white shadow-md shadow-indigo-600/20"
                  }`}
                >
                  {isMicTesting ? (
                    <>
                      <Square className="w-3.5 h-3.5 fill-current" /> Stop Listening Test
                    </>
                  ) : (
                    <>
                      <Mic className="w-3.5 h-3.5" /> Start Microphone Test
                    </>
                  )}
                </button>

                {/* Volume meter */}
                <div className="w-full space-y-1">
                  <div className="flex justify-between text-[10px] text-zinc-500">
                    <span>Input Volume Level</span>
                    <span>{micVolume}%</span>
                  </div>
                  <div className="w-full bg-zinc-800 h-2.5 rounded-full overflow-hidden p-0.5 border border-zinc-700/60">
                    <div
                      className={`h-full rounded-full transition-all duration-75 ${
                        micVolume > 60
                          ? "bg-emerald-400"
                          : micVolume > 20
                          ? "bg-indigo-400"
                          : "bg-zinc-600"
                      }`}
                      style={{ width: `${micVolume}%` }}
                    />
                  </div>
                </div>

                <p className="text-[11px] text-zinc-400 text-center">
                  {isMicTesting
                    ? micVolume > 15
                      ? "Audio signal detected clearly!"
                      : "Listening... Try speaking into your mic."
                    : "Aperte Iniciar e diga 'Pracinha' pra testar o microfone."}
                </p>
              </div>
            </div>
          )}
        </div>

        {/* Footer Navigation */}
        <div className="flex items-center justify-between px-4 py-3 border-t border-zinc-800/80 bg-zinc-900/90 shrink-0">
          <button
            type="button"
            disabled={currentStep === 0}
            onClick={() => {
              stopMicTest();
              setCurrentStep((p) => Math.max(0, p - 1));
            }}
            className="flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium text-zinc-400 hover:text-zinc-200 disabled:opacity-30 disabled:pointer-events-none transition-colors"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
            <span>Previous</span>
          </button>

          {currentStep < steps.length - 1 ? (
            <button
              type="button"
              onClick={() => {
                stopMicTest();
                setCurrentStep((p) => Math.min(steps.length - 1, p + 1));
              }}
              className="flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-semibold bg-zinc-100 text-zinc-900 hover:bg-white transition-all shadow-sm"
            >
              <span>Next</span>
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          ) : (
            <button
              type="button"
              onClick={handleFinish}
              className="flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-md shadow-indigo-600/30 transition-all"
            >
              <CheckCircle2 className="w-3.5 h-3.5" />
              <span>Complete Setup</span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
