import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it, vi} from 'vitest';

const config = vi.hoisted(() => ({
  enabled: true,
  welcome_message: 'Hi',
  starter_questions: [],
  unavailable_message: 'Offline',
  max_message_chars: 2000,
}));

vi.mock('@/features/assistant/api', () => ({
  DEFAULT_ASSISTANT_CONFIG: config,
  fetchAssistantConfig: () => Promise.resolve(config),
  sendAssistantMessage: vi.fn(),
}));

import {AssistantWidget} from '@/features/assistant/components/widget/AssistantWidget';

describe('AssistantWidget keyboard focus', () => {
  afterEach(cleanup);

  it('focuses the message box on open and Escape closes and refocuses the launcher', () => {
    render(<AssistantWidget />);
    const launcher = screen.getByRole('button', {name: /open chat assistant/i});
    fireEvent.click(launcher);
    expect(document.activeElement).toBe(screen.getByRole('textbox', {name: 'Message'}));

    fireEvent.keyDown(screen.getByRole('textbox', {name: 'Message'}), {key: 'Escape'});
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.activeElement).toBe(launcher);
  });
});
