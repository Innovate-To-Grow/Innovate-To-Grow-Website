import {useAppPage} from '@/hooks/useAppPage';
import {Link} from 'react-router';
import {CurrentProjectsView} from '@/features/projects/components/views/pages/CurrentProjectsView';
import {useCurrentProjectGridData} from '@/features/projects/hooks/data/useProjectGridData.ts';

export const ProjectsPage = () => {
  const {title: pastTitle} = useAppPage('/past-projects');
  const {title, intro, empty_heading, empty_message, search_placeholder} = useAppPage('/current-projects');
  const {rows, loading, error, refetch, classLabels} = useCurrentProjectGridData();

  return (
    <CurrentProjectsView
      title={title}
      lede={intro}
      rows={rows}
      loading={loading}
      error={error}
      onRetry={refetch}
      classLabels={classLabels}
      namespace="current-projects"
      searchPlaceholder={search_placeholder}
      emptyTitle={empty_heading || 'No current projects yet'}
      emptyMessage={empty_message || ''}
      emptyActions={
        <Link className="itg-btn itg-btn-outline" to="/past-projects">
          {`Search ${pastTitle}`}
        </Link>
      }
      countLabel="projects"
    />
  );
};
