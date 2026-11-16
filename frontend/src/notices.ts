import type { ServerStatus } from "./api";

// Only Vercel limits uploads, so a limit means this is the online version
export function isOnline(status: ServerStatus | null): boolean {
  return status !== null && status.maxUploadBytes !== null;
}

export function realesrganWarning(online: boolean): string {
  return online
    ? "ონლაინ ვერსიას Real-ESRGAN-ისთვის ვიდეობარათი არ აქვს, ამიტომ AI გაუმჯობესება მარტივ 2× გამადიდებელს იყენებს. სრული AI ხარისხისთვის გამოიყენე დესკტოპ აპლიკაცია."
    : "Real-ESRGAN დაყენებული არ არის, ამიტომ AI გაუმჯობესება მარტივ 2× გამადიდებელს გამოიყენებს. დასაყენებლად ინტერნეტთან კავშირისას გახსენი Image Studio მისი launcher-ით, ან გაუშვი npm run setup.";
}

export function backgroundWarning(online: boolean): string {
  return online
    ? "ფონის მოშორება ონლაინ ვერსიაში ახლა მიუწვდომელია."
    : "ფონის მოშორება დაყენებული არ არის. დასაყენებლად ინტერნეტთან კავშირისას გახსენი Image Studio მისი launcher-ით, ან გაუშვი npm run setup.";
}
