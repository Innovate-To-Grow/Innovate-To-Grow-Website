import {useSessionKey} from '../subscription/useSessionKey';
import {SubscribePageContent} from './SubscribePageContent';

/** The subscriptions page; it starts over when the member signs out or another member signs in. */
export const SubscribePage = () => <SubscribePageContent key={useSessionKey()} />;
