/**
 * Money helpers. Amounts are handled as integer cents so that sums and
 * divisions do not accumulate binary floating-point error (0.1 + 0.2).
 */

export const toCents = (amount: number | string | null | undefined): number => {
  const value = typeof amount === 'string' ? Number(amount) : amount ?? 0;
  if (!Number.isFinite(value)) return 0;
  return Math.round(value * 100);
};

export const fromCents = (cents: number): number => Math.round(cents) / 100;

const formatters = new Map<string, Intl.NumberFormat>();

export const formatMoney = (amount: number, fractionDigits: 0 | 2 = 2, currency = 'USD'): string => {
  const key = `${currency}:${fractionDigits}`;
  let formatter = formatters.get(key);
  if (!formatter) {
    formatter = new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency,
      minimumFractionDigits: fractionDigits,
      maximumFractionDigits: fractionDigits,
    });
    formatters.set(key, formatter);
  }
  return formatter.format(Number.isFinite(amount) ? amount : 0);
};

export const formatCents = (cents: number, fractionDigits: 0 | 2 = 2): string => formatMoney(fromCents(cents), fractionDigits);

/** Unit price of a line whose total is known, rounded to the cent. */
export const unitPriceCents = (totalCents: number, quantity: number): number =>
  quantity > 0 ? Math.round(totalCents / quantity) : totalCents;

export interface EmiBreakdown {
  loanCents: number;
  monthlyCents: number;
  totalPaymentCents: number;
  totalInterestCents: number;
  months: number;
}

/**
 * Standard amortised EMI. The monthly instalment is rounded to the cent and
 * totals are derived from the rounded instalment, so the figures shown always
 * add up. Inputs are clamped to sensible ranges.
 */
export const calculateEmi = (
  priceCents: number,
  downPaymentCents: number,
  annualRatePercent: number,
  years: number,
): EmiBreakdown => {
  const price = Math.max(0, Math.round(priceCents));
  const down = Math.min(price, Math.max(0, Math.round(Number.isFinite(downPaymentCents) ? downPaymentCents : 0)));
  const loanCents = price - down;
  const months = Math.max(0, Math.round((Number.isFinite(years) ? years : 0) * 12));
  const rate = Math.max(0, Number.isFinite(annualRatePercent) ? annualRatePercent : 0) / 100 / 12;

  if (loanCents === 0 || months === 0) {
    return { loanCents, monthlyCents: 0, totalPaymentCents: 0, totalInterestCents: 0, months };
  }

  const monthly = rate === 0
    ? loanCents / months
    : (loanCents * rate * Math.pow(1 + rate, months)) / (Math.pow(1 + rate, months) - 1);
  const monthlyCents = Math.round(monthly); // nearest cent
  const totalPaymentCents = monthlyCents * months;
  return {
    loanCents,
    monthlyCents,
    totalPaymentCents,
    totalInterestCents: Math.max(0, totalPaymentCents - loanCents),
    months,
  };
};

/** Catalogue-style price: whole dollars unless the amount has cents. */
export const formatPrice = (amount: number): string => {
  const cents = toCents(amount);
  return formatMoney(fromCents(cents), cents % 100 === 0 ? 0 : 2);
};

/** Exact sum of money amounts (summed in cents). */
export const sumMoney = (amounts: Array<number | null | undefined>): number =>
  fromCents(amounts.reduce<number>((acc, value) => acc + toCents(value ?? 0), 0));
