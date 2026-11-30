export type ExpiryPreset = "never" | "1h" | "1d" | "7d" | "30d" | "custom";

export type Expiry = {
  preset: ExpiryPreset;
  custom: string;
};

export const expiryOptions: { value: ExpiryPreset; label: string; ms?: number }[] = [
  { value: "never", label: "бессрочно" },
  { value: "1h", label: "1 час", ms: 3_600_000 },
  { value: "1d", label: "1 день", ms: 86_400_000 },
  { value: "7d", label: "7 дней", ms: 7 * 86_400_000 },
  { value: "30d", label: "30 дней", ms: 30 * 86_400_000 },
  { value: "custom", label: "до даты" },
];

export const noExpiry: Expiry = { preset: "never", custom: "" };

export function expiryFromISO(iso: string | null): Expiry {
  return iso ? { preset: "custom", custom: toLocalInput(new Date(iso)) } : noExpiry;
}

export function expiryToISO(expiry: Expiry, now = Date.now()): string | undefined {
  if (expiry.preset === "custom") {
    return expiry.custom ? new Date(expiry.custom).toISOString() : undefined;
  }
  const ms = expiryOptions.find((option) => option.value === expiry.preset)?.ms;
  return ms ? new Date(now + ms).toISOString() : undefined;
}

export function toLocalInput(date: Date): string {
  const shifted = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return shifted.toISOString().slice(0, 16);
}
