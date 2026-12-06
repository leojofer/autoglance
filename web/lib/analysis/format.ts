const MINUS = "−";

const signed = (value: number, text: string) => (value < 0 ? MINUS : "+") + text;

/** A rate as a percentage: 0.1586 → "15.9%", or "16%" with no decimals. */
export function percent(rate: number, decimals = 1): string {
  return `${(rate * 100).toFixed(decimals)}%`;
}

/** Change relative to before: 0.1102 → 0.1586 is "+44%". */
export function relativeChange(before: number, delta: number): string {
  if (before === 0) return signed(delta, "∞");
  const change = Math.round((delta / before) * 100);
  return signed(change, `${Math.abs(change)}%`);
}

/** A rate's change in percentage points: −0.11 → "−11 pts". */
export function points(delta: number): string {
  const change = Math.round(delta * 100);
  return signed(change, `${Math.abs(change)} pts`);
}

export function money(value: number): string {
  return `$${value.toFixed(2)}`;
}
