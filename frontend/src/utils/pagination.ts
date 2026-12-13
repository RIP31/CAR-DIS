/** Reads the `X-Total-Count` header the API sends with every list response. */
export const readTotalCount = (headers: unknown, fallback: number): number => {
  const raw = (headers as Record<string, unknown> | undefined)?.['x-total-count'];
  if (raw === undefined || raw === null || raw === '') return fallback;
  const total = Number(raw);
  return Number.isFinite(total) && total >= 0 ? total : fallback;
};
