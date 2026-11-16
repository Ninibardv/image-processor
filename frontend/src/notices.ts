import type { ServerStatus } from "./api";

// Only Vercel limits uploads, so a limit means this is the online version
export function isOnline(status: ServerStatus | null): boolean {
  return status !== null && status.maxUploadBytes !== null;
}

export function realesrganWarning(online: boolean): string {
  return online
    ? "The online version has no graphics card for Real-ESRGAN, so AI Enhance uses the basic 2× upscaler. For full AI quality, use the desktop app."
    : "Real-ESRGAN isn't installed, so AI Enhance will use the basic 2× upscaler. To install it, start Image Studio with its launcher while online, or run npm run setup.";
}

export function backgroundWarning(online: boolean): string {
  return online
    ? "Background removal isn't available online right now."
    : "Background removal isn't installed. To install it, start Image Studio with its launcher while online, or run npm run setup.";
}
