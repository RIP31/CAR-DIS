export const MAX_IMAGE_BYTES = 4 * 1024 * 1024;
export const ACCEPTED_IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp'];

/** Client-side pre-check; the server re-validates the actual file bytes. */
export const checkImageFile = (file: File): string | null => {
  if (!ACCEPTED_IMAGE_TYPES.includes(file.type)) return 'Only JPEG, PNG or WebP images can be uploaded.';
  if (file.size > MAX_IMAGE_BYTES) return 'Images must be 4 MB or smaller.';
  if (file.size === 0) return 'The selected file is empty.';
  return null;
};
