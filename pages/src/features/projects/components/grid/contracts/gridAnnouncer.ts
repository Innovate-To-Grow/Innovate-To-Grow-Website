import {createContext, useContext} from 'react';

/**
 * Writes a message to the grid's one persistent, visually hidden live region (ProjectGridTable). Row controls
 * such as Copy Project Link announce through it, so the message is read out reliably (a live region added with
 * its text often is not) and rows carry no empty live region each. null outside a ProjectGridTable.
 */
export type GridAnnounce = (message: string) => void;

export const GridAnnouncerContext = createContext<GridAnnounce | null>(null);

export const useGridAnnouncer = () => useContext(GridAnnouncerContext);
