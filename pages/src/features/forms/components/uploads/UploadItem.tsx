import {useEffect, useRef} from 'react';
import {formatSize, previewable} from './uploadRules';
import type {UploadEntry} from './uploadEntries';

/** A local preview of a chosen PNG or JPEG: an object URL of the file on this device, revoked when not shown. */
const LocalPreview = ({file}: {file: File}) => {
  const image = useRef<HTMLImageElement>(null);
  useEffect(() => {
    const node = image.current;
    if (!node || typeof URL.createObjectURL !== 'function') return;
    const objectUrl = URL.createObjectURL(file);
    node.src = objectUrl;
    return () => {
      node.removeAttribute('src');
      URL.revokeObjectURL(objectUrl);
    };
  }, [file]);
  return <img className="dynamic-form-file-thumb" ref={image} alt="" />;
};

interface UploadItemProps {
  entry: UploadEntry;
  onRetry: () => void;
  onRemove: () => void;
}

function statusText(entry: UploadEntry): string {
  switch (entry.status) {
    case 'uploading':
      return `Uploading… ${Math.round(entry.progress * 100)}%`;
    case 'removing':
      return 'Removing…';
    case 'failed':
      return 'Not uploaded.';
    default:
      return entry.kept ? 'Already attached to this response.' : 'Uploaded.';
  }
}

/** One file: name, size, progress or result, an image preview where safe, and Retry / Remove. */
export const UploadItem = ({entry, onRetry, onRemove}: UploadItemProps) => {
  const percent = Math.round(entry.progress * 100);
  const removeLabel = entry.status === 'uploading' ? 'Cancel' : 'Remove';
  return (
    <li className={`dynamic-form-file dynamic-form-file--${entry.status}`}>
      {entry.file && previewable(entry.file) ? <LocalPreview file={entry.file} /> : null}
      <div className="dynamic-form-file-info">
        <span className="dynamic-form-file-name">{entry.name}</span>
        <span className="dynamic-form-file-meta">
          {entry.kept ? '' : `${formatSize(entry.size)} · `}
          {statusText(entry)}
        </span>
        {entry.status === 'uploading' ? (
          <progress className="dynamic-form-file-progress" max={100} value={percent} aria-label={`Uploading ${entry.name}`}>
            {percent}%
          </progress>
        ) : null}
        {entry.error ? (
          <span className="itg-error dynamic-form-inline-error" role="alert">
            {entry.error}
          </span>
        ) : null}
      </div>
      <div className="dynamic-form-file-actions">
        {entry.status === 'failed' && entry.retryable && entry.file ? (
          <button type="button" className="itg-btn itg-btn-outline" onClick={onRetry} aria-label={`Retry ${entry.name}`}>
            Retry
          </button>
        ) : null}
        <button
          type="button"
          className="itg-btn itg-btn-text"
          onClick={onRemove}
          disabled={entry.status === 'removing'}
          aria-label={`${removeLabel} ${entry.name}`}
        >
          {removeLabel}
        </button>
      </div>
    </li>
  );
};
