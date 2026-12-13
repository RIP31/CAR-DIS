import React, { useRef, useState } from 'react';
import { Upload } from 'lucide-react';
import api, { getErrorMessage } from '../services/api';
import { useToast } from '../context/ToastContext';
import { ACCEPTED_IMAGE_TYPES, checkImageFile } from '../utils/images';

interface ImageUploadButtonProps {
  onUploaded: (url: string) => void;
}

/** Admin-only: uploads an image to storage and returns its public URL. */
const ImageUploadButton: React.FC<ImageUploadButtonProps> = ({ onUploaded }) => {
  const inputRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const { showToast } = useToast();

  const handleChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    const problem = checkImageFile(file);
    if (problem) {
      showToast(problem, 'warning');
      return;
    }
    const body = new FormData();
    body.append('file', file);
    setUploading(true);
    try {
      const response = await api.post<{ url: string }>('/api/vehicles/images', body);
      onUploaded(response.data.url);
      showToast('Image uploaded.', 'success');
    } catch (err) {
      showToast(getErrorMessage(err, 'Image upload failed.'), 'error');
    } finally {
      setUploading(false);
    }
  };

  return (
    <>
      <input
        ref={inputRef}
        type="file"
        accept={ACCEPTED_IMAGE_TYPES.join(',')}
        className="hidden"
        onChange={handleChange}
        data-testid="image-upload-input"
      />
      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        disabled={uploading}
        className="shrink-0 inline-flex items-center gap-1.5 px-4 py-3 rounded-xl border border-slate-200 bg-slate-50 hover:bg-slate-100 text-xs font-bold uppercase tracking-wider text-slate-700 cursor-pointer disabled:opacity-50"
      >
        <Upload className="h-4 w-4" />
        {uploading ? 'Uploading...' : 'Upload'}
      </button>
    </>
  );
};

export default ImageUploadButton;
