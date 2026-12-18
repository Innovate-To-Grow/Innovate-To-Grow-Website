import {useCallback} from 'react';
import {requestStepUpCode, verifyStepUpCode} from '@/features/auth';
import type {FormTrustedChannel} from '@/features/forms/api';
import {useFormExtension, useInstanceState} from '../../extensions/extensionContext';
import {useCodeFlow, type SentCode} from '../../verification/useCodeFlow';
import {keepStepUpGrant} from './stepUpGrant';

const PREVIEW_GRANT = 'preview';

interface StepUpOptions {
  storeKey: string;
  channels: FormTrustedChannel[];
  /** Called with a fresh grant once the code was right. */
  onGrant: (grant: string) => void | Promise<void>;
}

/**
 * Proving it is really the member before an account change: one code to an already verified email address or phone
 * number of the member's choice buys a short-lived grant (kept in this tab's memory only, and reused while valid).
 * A preview sends nothing and gets a stand-in grant that is never sent anywhere.
 */
export function useStepUp({storeKey, channels, onGrant}: StepUpOptions) {
  const {preview, memberId} = useFormExtension();
  const [chosenId, setChosenId] = useInstanceState<string | null>(`${storeKey}:channel`, null);
  const channel = channels.find((candidate) => candidate.contact_id === chosenId) ?? channels[0] ?? null;

  const send = useCallback(async (): Promise<SentCode> => {
    if (!channel) return {};
    if (preview) return {destination: channel.masked};
    const sent = await requestStepUpCode({contact_kind: channel.kind, contact_id: channel.contact_id});
    return {challengeId: sent.challenge_id, destination: sent.destination || channel.masked};
  }, [channel, preview]);

  const verify = useCallback(
    async (code: string, challengeId: string | null): Promise<string> => {
      if (preview || !channel) return PREVIEW_GRANT;
      const granted = await verifyStepUpCode({
        contact_kind: channel.kind,
        contact_id: channel.contact_id,
        challenge_id: challengeId ?? '',
        code,
      });
      if (memberId) keepStepUpGrant(memberId, granted.grant, granted.expires_at);
      return granted.grant;
    },
    [channel, memberId, preview],
  );

  const flow = useCodeFlow<string>({storeKey: `${storeKey}:code`, send, verify, onVerified: onGrant});

  /** A different channel needs its own code: any code already sent is dropped. */
  const choose = (contactId: string) => {
    setChosenId(contactId);
    if (flow.state.phase !== 'idle' || flow.state.error) flow.reset();
  };

  return {flow, channel, choose};
}

export type StepUp = ReturnType<typeof useStepUp>;
