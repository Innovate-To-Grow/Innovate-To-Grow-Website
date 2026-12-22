import {useLocation} from 'react-router';

/** Shows the router's current location, so tests can assert in-app navigation. */
export const LocationProbe = () => {
  const location = useLocation();
  return <output data-testid="location">{`${location.pathname}${location.search}${location.hash}`}</output>;
};
