import {LoadingIndicator} from '@/components/LoadingIndicator';
import {useCopyLink} from '@/hooks/useCopyLink';
import {useGridAnnouncer} from '../contracts/gridAnnouncer';
import {useProjectGridDetails} from '../../../hooks/list/useProjectGridDetails';
import {getProjectGridRowHref, type ProjectGridLinkScope, type ProjectGridRow} from '../contracts/projectGrid';
import {ProjectPageLink} from './ProjectTitleWithChips';

interface ProjectGridRowDetailsProps {
  row: ProjectGridRow;
  scope: ProjectGridLinkScope;
  loadMissingDetails?: boolean;
  /**
   * Loading and load errors are status messages. Off when View All Details opened every row at once: a screen
   * reader would hear one message per row, so the grid says it once instead.
   */
  announce?: boolean;
}

const COPY_MESSAGES = {
  copied: 'Project link copied.',
  failed: 'Could not copy the link. Use Open the Project Page and copy its address.',
};

/**
 * Copies the project's page URL; past-project rows offer it so a single project can be passed on. The outcome is
 * shown beside the button and, inside a grid, read out through the grid's persistent live region; only a row
 * rendered on its own (no grid) makes its message a status itself.
 */
const CopyProjectLinkButton = ({href, title}: {href: string; title: string}) => {
  const {status, tone, copy} = useCopyLink(COPY_MESSAGES);
  const announce = useGridAnnouncer();
  const copyAndAnnounce = async () => {
    const copied = await copy(href);
    announce?.(copied ? COPY_MESSAGES.copied : COPY_MESSAGES.failed);
  };

  return (
    <>
      <button
        type="button"
        className="itg-btn itg-btn-text project-grid-copy-link"
        onClick={() => void copyAndAnnounce()}
      >
        Copy Project Link{' '}
        <span className="sr-only">{`for ${title}`}</span>
      </button>
      {status ? (
        <span
          className={`project-grid-copy-status ${tone === 'error' ? 'itg-error' : 'itg-success'}`}
          role={announce ? undefined : 'status'}
        >
          {status}
        </span>
      ) : null}
    </>
  );
};

export function ProjectGridRowDetails({row, scope, loadMissingDetails = false, announce = true}: ProjectGridRowDetailsProps) {
  const href = getProjectGridRowHref(row, scope);
  const {details, loading, error, loaded, retry} = useProjectGridDetails(row, loadMissingDetails);

  return (
    <>
      {loading ? (
        <p className="project-grid-detail-state" role={announce ? 'status' : undefined}>
          <LoadingIndicator label="Loading project details…" />
        </p>
      ) : null}
      {error ? (
        // Try Again is an outline button: the row's failure does not outrank the page's own actions.
        <div className="project-grid-detail-error">
          <p className="itg-error" role={announce ? 'alert' : undefined}>
            Unable to load project details.
          </p>
          <button type="button" className="itg-btn itg-btn-outline" onClick={retry}>
            Try Again{' '}
            <span className="sr-only">{`for ${row.project_title}`}</span>
          </button>
        </div>
      ) : null}
      {details.abstract ? <p className="project-grid-detail-abstract">{details.abstract}</p> : null}
      {details.student_names ? (
        <p className="project-grid-detail-members">
          <strong>Team members:</strong> <span>{details.student_names}</span>
        </p>
      ) : null}
      {loaded && !details.abstract && !details.student_names ? (
        <p className="project-grid-detail-state">No abstract or student names available.</p>
      ) : null}
      {href ? (
        <div className="project-grid-detail-links">
          {/* Named after the project, so a list of the page's links tells them apart. */}
          <ProjectPageLink className="project-grid-individual-link" href={href} scope={scope}>
            Open the Project Page{' '}
            <span className="sr-only">{`for ${row.project_title}`}</span>
          </ProjectPageLink>
          {scope === 'past' ? <CopyProjectLinkButton href={href} title={row.project_title} /> : null}
        </div>
      ) : null}
    </>
  );
}
