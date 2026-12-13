/** Show only the last `visible` characters of a sensitive value. */
export const maskValue = (value: string | null | undefined, visible = 4): string => {
  if (!value) return '';
  const trimmed = value.trim();
  if (trimmed.length <= visible) return '*'.repeat(trimmed.length);
  return `${'*'.repeat(Math.min(8, trimmed.length - visible))}${trimmed.slice(-visible)}`;
};

/** Today's date in the user's local time zone as YYYY-MM-DD (for <input type="date">). */
export const localDateISO = (date: Date = new Date()): string => {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, '0');
  const d = String(date.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
};

export const PHONE_PATTERN = /^\+?[0-9 ()\-.]{6,20}$/;
export const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export const isValidPhone = (value: string): boolean =>
  PHONE_PATTERN.test(value.trim()) && value.replace(/\D/g, '').length >= 6;

/** Mirrors the server's password rules so users get feedback before submitting. */
export const validatePassword = (password: string): string | null => {
  if (password.length < 8) return 'Password must be at least 8 characters long';
  if (new TextEncoder().encode(password).length > 72) return 'Password is too long (maximum 72 bytes)';
  if (!/[A-Za-z]/.test(password) || !/\d/.test(password)) return 'Password must contain at least one letter and one number';
  return null;
};
