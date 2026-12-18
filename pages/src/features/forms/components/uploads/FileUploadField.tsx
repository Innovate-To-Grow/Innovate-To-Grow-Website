import {useFormExtension} from '../extensions/extensionContext';
import {joinIds, type FieldControlProps} from '../fields/shell/fieldTypes';
import {UploadItem} from './UploadItem';
import {acceptAttribute, restrictionsText} from './uploadRules';
import {useUploads} from './useUploads';

/**
 * A file question: what may be uploaded, a file picker, and each chosen file with its upload progress, result,
 * Retry and Remove. Files are uploaded privately as soon as they are chosen; the answer holds their upload ids.
 * A preview lists the files on this device only and uploads nothing.
 */
export const FileUploadField = ({item, value, onChange, inputId, describedBy, invalid, disabled, preview}: FieldControlProps) => {
  const {available} = useFormExtension();
  const {entries, problems, limits, maxTotalBytes, add, retry, remove} = useUploads(item, value, onChange);
  const usable = available || preview;
  const rulesId = `${inputId}-rules`;
  const problemsId = `${inputId}-problems`;
  const full = entries.length >= limits.maxFiles;
  return (
    <div className="dynamic-form-files">
      <p className="itg-field-hint" id={rulesId}>
        {restrictionsText(limits, maxTotalBytes)}
      </p>
      <input
        id={inputId}
        className="dynamic-form-file-input"
        type="file"
        multiple={limits.maxFiles > 1}
        accept={acceptAttribute(limits.types)}
        disabled={disabled || full || !usable}
        aria-describedby={joinIds(rulesId, problems.length > 0 && problemsId, describedBy)}
        aria-invalid={invalid || undefined}
        onChange={(event) => {
          add(Array.from(event.target.files ?? []));
          // The same file may be chosen again after it was removed.
          event.target.value = '';
        }}
      />
      {full ? <p className="itg-field-hint">Remove a file to choose a different one.</p> : null}
      {usable ? null : <p className="itg-field-hint">File uploads are not available here.</p>}
      {problems.length ? (
        <ul className="itg-error dynamic-form-file-problems" id={problemsId} role="alert">
          {problems.map((problem) => (
            <li key={problem}>{problem}</li>
          ))}
        </ul>
      ) : null}
      {entries.length ? (
        <ul className="dynamic-form-file-list" aria-label={`Files for ${item.label}`}>
          {entries.map((entry) => (
            <UploadItem key={entry.key} entry={entry} onRetry={() => retry(entry)} onRemove={() => void remove(entry)} />
          ))}
        </ul>
      ) : null}
      {preview ? <p className="itg-field-hint">Preview: files are listed here but not uploaded.</p> : null}
    </div>
  );
};
