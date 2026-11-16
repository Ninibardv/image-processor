import type { ServerStatus } from "./api";

// Only Vercel limits uploads, so a limit means this is the online version
export function isOnline(status: ServerStatus | null): boolean {
  return status !== null && status.maxUploadBytes !== null;
}

// Without Real-ESRGAN, AI Enhance uses the light 4× model when the
// backend has it, else the basic 2× upscaler
export function realesrganWarning(online: boolean, light: boolean): string {
  if (light) {
    return online
      ? "ონლაინ ვერსიაში AI გაუმჯობესება მსუბუქ 4× მოდელს იყენებს. დესკტოპ აპლიკაციაში წვრილი დეტალი ოდნავ მეტია."
      : "Real-ESRGAN დაყენებული არ არის, ამიტომ AI გაუმჯობესება მსუბუქ 4× მოდელს იყენებს. სრული ხარისხისთვის ინტერნეტთან კავშირისას გახსენი Image Studio მისი launcher-ით, ან გაუშვი npm run setup.";
  }

  return online
    ? "ონლაინ ვერსიას Real-ESRGAN-ისთვის ვიდეობარათი არ აქვს, ამიტომ AI გაუმჯობესება მარტივ 2× გამადიდებელს იყენებს. სრული AI ხარისხისთვის გამოიყენე დესკტოპ აპლიკაცია."
    : "Real-ESRGAN დაყენებული არ არის, ამიტომ AI გაუმჯობესება მარტივ 2× გამადიდებელს გამოიყენებს. დასაყენებლად ინტერნეტთან კავშირისას გახსენი Image Studio მისი launcher-ით, ან გაუშვი npm run setup.";
}

export function backgroundWarning(online: boolean): string {
  return online
    ? "ფონის მოშორება ონლაინ ვერსიაში ახლა მიუწვდომელია."
    : "ფონის მოშორება დაყენებული არ არის. დასაყენებლად ინტერნეტთან კავშირისას გახსენი Image Studio მისი launcher-ით, ან გაუშვი npm run setup.";
}
