import { describe, it, expect } from 'vitest';
import { calculateEmi, formatCents, formatPrice, sumMoney, toCents, unitPriceCents } from '../utils/money';
import { isValidPhone, localDateISO, maskValue, validatePassword } from '../utils/format';
import { readTotalCount } from '../utils/pagination';
import { checkImageFile } from '../utils/images';
import { parseTimeline } from '../utils/timeline';
import { summarizeError } from '../utils/logger';

describe('money', () => {
  it('converts to integer cents without float drift', () => {
    expect(toCents(0.1) + toCents(0.2)).toBe(30);
    expect(toCents('19.99')).toBe(1999);
    expect(toCents(Number.NaN)).toBe(0);
    expect(sumMoney([0.1, 0.2, 0.3])).toBe(0.6);
  });

  it('formats prices consistently', () => {
    expect(formatPrice(52000)).toBe('$52,000');
    expect(formatPrice(52000.1)).toBe('$52,000.10');
    expect(formatCents(123456)).toBe('$1,234.56');
  });

  it('derives unit prices to the cent', () => {
    expect(unitPriceCents(10000, 3)).toBe(3333);
    expect(unitPriceCents(10000, 0)).toBe(10000);
  });

  it('calculates an amortised EMI whose totals add up', () => {
    const emi = calculateEmi(toCents(30000), toCents(5000), 6, 5);
    expect(emi.loanCents).toBe(2500000);
    expect(emi.months).toBe(60);
    // Known value: 25,000 at 6% for 60 months = 483.32 / month.
    expect(emi.monthlyCents).toBe(48332);
    expect(emi.totalPaymentCents).toBe(emi.monthlyCents * 60);
    expect(emi.totalInterestCents).toBe(emi.totalPaymentCents - emi.loanCents);
  });

  it('handles zero interest, zero loan and bad input', () => {
    expect(calculateEmi(120000, 0, 0, 1).monthlyCents).toBe(10000);
    expect(calculateEmi(100000, 200000, 5, 5)).toMatchObject({ loanCents: 0, monthlyCents: 0 });
    expect(calculateEmi(100000, -50, Number.NaN, 5).loanCents).toBe(100000);
    expect(calculateEmi(100000, 0, 5, 0).monthlyCents).toBe(0);
  });
});

describe('format helpers', () => {
  it('masks sensitive values', () => {
    expect(maskValue('AB1234567')).toBe('*****4567');
    expect(maskValue('123')).toBe('***');
    expect(maskValue('')).toBe('');
    expect(maskValue(null)).toBe('');
  });

  it('validates passwords like the server', () => {
    expect(validatePassword('short1')).toMatch(/at least 8/);
    expect(validatePassword('allletters')).toMatch(/letter and one number/);
    expect(validatePassword('Password123')).toBeNull();
  });

  it('validates phone numbers', () => {
    expect(isValidPhone('+1 (555) 010-0100')).toBe(true);
    expect(isValidPhone('12-3')).toBe(false);
    expect(isValidPhone('call me')).toBe(false);
  });

  it('formats local dates as YYYY-MM-DD', () => {
    expect(localDateISO(new Date(2026, 0, 5))).toBe('2026-01-05');
  });
});

describe('misc utils', () => {
  it('reads the total count header', () => {
    expect(readTotalCount({ 'x-total-count': '42' }, 3)).toBe(42);
    expect(readTotalCount({}, 3)).toBe(3);
    expect(readTotalCount({ 'x-total-count': 'abc' }, 3)).toBe(3);
  });

  it('pre-checks image files', () => {
    expect(checkImageFile(new File(['x'], 'a.png', { type: 'image/png' }))).toBeNull();
    expect(checkImageFile(new File(['x'], 'a.svg', { type: 'image/svg+xml' }))).toMatch(/JPEG, PNG or WebP/);
    expect(checkImageFile(new File([], 'a.png', { type: 'image/png' }))).toMatch(/empty/);
  });

  it('parses structured and legacy timelines', () => {
    expect(parseTimeline([{ status: 'Confirmed', timestamp: '2026-01-01T00:00:00Z' }])).toHaveLength(1);
    expect(parseTimeline(null)).toEqual([]);
  });

  it('summarizes errors without request data', () => {
    const summary = summarizeError({
      message: 'Request failed',
      response: { status: 500 },
      config: { headers: { 'X-CSRF-Token': 'secret-csrf' }, data: '{"govt_id_number":"A1234567"}' },
    });
    expect(summary).toBe('Request failed (HTTP 500)');
    expect(summary).not.toContain('secret-csrf');
    expect(summary).not.toContain('A1234567');
  });
});
