import type { TimelineEntry } from '../types';

/**
 * Normalise a reservation timeline. The API returns a JSON array; older
 * responses (and cached data) may still contain the legacy JSON string.
 */
export const parseTimeline = (timeline?: TimelineEntry[] | string | null): TimelineEntry[] => {
  if (!timeline) return [];
  if (Array.isArray(timeline)) return timeline;
  try {
    const parsed = JSON.parse(timeline);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
};
