// Wording for the X-AI-Engine header the backend sends with AI results
const ENGINE_LABELS: Record<string, string> = {
  realesrgan: "გაუმჯობესდა Real-ESRGAN-ით (AI 4×).",
  "realesrgan+lettering":
    "გაუმჯობესდა Real-ESRGAN-ით (AI 4×), ტექსტი გამკვეთრდა.",
  light:
    "გაუმჯობესდა AI 4×-ით, მსუბუქი მოდელით (Real-ESRGAN ვიდეობარათის გარეშე).",
  fsrcnn:
    "გაუმჯობესდა მარტივი 2× გამადიდებლით, რადგან Real-ESRGAN ხელმისაწვდომი არ იყო.",
  "not-needed":
    "ფოტო უკვე საკმარისად დიდია, ამიტომ AI გადიდების გარეშე გამკვეთრდა: AI წვრილ ტექსტსა და ლოგოებს გაბუნდოვნებდა.",
};

export function describeEngine(engine: string): string {
  return ENGINE_LABELS[engine] ?? `გაუმჯობესდა: ${engine}.`;
}
