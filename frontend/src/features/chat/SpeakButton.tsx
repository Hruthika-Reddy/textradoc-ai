import { Volume2Icon, VolumeXIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { speak, speechSupported, stopSpeaking } from "@/lib/speech";
import { usePreferences } from "@/store/preferences";

export function SpeakButton({ text, language }: { text: string; language: string | null }) {
  const enabled = usePreferences((s) => s.readAloud);
  const [speaking, setSpeaking] = useState(false);
  const speakingRef = useRef(false);
  useEffect(() => {
    speakingRef.current = speaking;
  }, [speaking]);
  // Leaving the page (or thread) stops this answer, not someone else's.
  useEffect(() => () => {
    if (speakingRef.current) stopSpeaking();
  }, []);
  if (!enabled || !speechSupported()) return null;
  return (
    <Button
      variant="ghost"
      size="icon-sm"
      aria-label={speaking ? "Stop reading aloud" : "Read aloud"}
      aria-pressed={speaking}
      onClick={() => {
        if (speaking) {
          stopSpeaking();
          setSpeaking(false);
        } else if (speak(text, language, () => setSpeaking(false))) setSpeaking(true);
      }}
    >
      {speaking ? <VolumeXIcon /> : <Volume2Icon />}
    </Button>
  );
}
