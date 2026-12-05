"use client";

import React, { useEffect, useRef } from "react";
import { cn } from "@/lib/utils";

interface VoiceWaveformProps {
  active: boolean;
  isDark?: boolean;
  compact?: boolean;
  /** Keep false while Web SpeechRecognition is active so a second mic stream never interrupts capture on Windows/Bluetooth mics. */
  useMicStream?: boolean;
  className?: string;
}

const COMPACT_PROFILE = [0.45, 0.72, 1.0, 0.65, 0.9, 0.78, 0.94, 0.56, 0.38];
const FULL_PROFILE = [0.42, 0.56, 0.62, 1.0, 0.66, 0.88, 0.74, 0.86, 0.92, 0.45, 0.52, 0.36];

/**
 * Compact inline multi-bar audio waveform that lives inside the composer voice orb/pill.
 */
export function VoiceWaveform({
  active,
  isDark = false,
  compact = true,
  useMicStream = false,
  className,
}: VoiceWaveformProps) {
  const profile = compact ? COMPACT_PROFILE : FULL_PROFILE;
  const barCount = profile.length;
  const barRefs = useRef<Array<HTMLSpanElement | null>>([]);

  useEffect(() => {
    if (!active) return;

    const prefersReducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;

    let audioCtx: AudioContext | null = null;
    let analyser: AnalyserNode | null = null;
    let freqData: Uint8Array<ArrayBuffer> | null = null;
    let micStream: MediaStream | null = null;
    let disposed = false;

    if (useMicStream && typeof navigator !== "undefined" && navigator.mediaDevices?.getUserMedia) {
      navigator.mediaDevices
        .getUserMedia({ audio: true })
        .then((stream) => {
          if (disposed) {
            stream.getTracks().forEach((t) => t.stop());
            return;
          }
          micStream = stream;
          const Ctx =
            window.AudioContext ||
            (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
          if (!Ctx) return;
          audioCtx = new Ctx();
          const source = audioCtx.createMediaStreamSource(stream);
          analyser = audioCtx.createAnalyser();
          analyser.fftSize = 64;
          analyser.smoothingTimeConstant = 0.78;
          source.connect(analyser);
          freqData = new Uint8Array(new ArrayBuffer(analyser.frequencyBinCount));
        })
        .catch(() => {
          // Graceful fallback to organic simulated speech cadence when mic stream isn't exposed
        });
    }

    const smoothed = new Array<number>(barCount).fill(0.24);
    const startMs = performance.now();
    let rafId = 0;

    const tick = (now: number) => {
      if (disposed) return;
      const t = (now - startMs) * 0.001;

      if (analyser && freqData) {
        analyser.getByteFrequencyData(freqData);
      }

      const maxDelta = compact ? 13 : 17;
      for (let i = 0; i < barCount; i++) {
        let energy = 0.2;
        if (analyser && freqData) {
          const bin = Math.min(freqData.length - 1, 1 + Math.floor((i / barCount) * 14));
          const micSample = freqData[bin] / 255;
          const gentleIdle = 0.18 + 0.09 * Math.sin(t * 4.2 + i * 0.7);
          energy = Math.max(gentleIdle, Math.min(1, micSample * 1.7));
        } else if (!prefersReducedMotion) {
          const syllable =
            0.36 +
            0.3 * Math.sin(t * 6.4 + i * 0.65) +
            0.22 * Math.cos(t * 10.2 - i * 0.9) +
            0.12 * Math.sin(t * 15.0 + i * 1.4);
          energy = Math.max(0.16, Math.min(1, syllable));
        }

        smoothed[i] += (energy - smoothed[i]) * 0.28;
        const heightPx = Math.round(3.5 + smoothed[i] * profile[i] * maxDelta);
        const opacity = 0.5 + smoothed[i] * profile[i] * 0.5;

        const el = barRefs.current[i];
        if (el) {
          el.style.height = `${heightPx}px`;
          el.style.opacity = `${Math.min(1, opacity).toFixed(2)}`;
        }
      }

      rafId = requestAnimationFrame(tick);
    };

    rafId = requestAnimationFrame(tick);

    return () => {
      disposed = true;
      cancelAnimationFrame(rafId);
      if (micStream) micStream.getTracks().forEach((tr) => tr.stop());
      if (audioCtx) void audioCtx.close().catch(() => {});
    };
  }, [active, barCount, compact, profile, useMicStream]);

  return (
    <div
      className={cn(
        "inline-flex items-center select-none",
        compact ? "gap-[2.5px] h-[18px]" : "gap-[3px] h-[24px]",
        className
      )}
      data-testid="astra-voice-waveform"
      aria-label="Voice waveform"
    >
      {profile.map((w, idx) => (
        <span
          key={idx}
          ref={(el) => {
            barRefs.current[idx] = el;
          }}
          className={cn(
            "rounded-full transition-[background-color] duration-150",
            compact ? "w-[2.5px]" : "w-[3px]",
            idx === 2 || idx === 4 || idx === 6
              ? "bg-[#FF7A14]"
              : isDark
                ? "bg-slate-200"
                : "bg-[#334155]"
          )}
          style={{ height: `${Math.round(4 + w * (compact ? 7 : 9))}px`, opacity: 0.78 }}
        />
      ))}
    </div>
  );
}
