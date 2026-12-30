import {useCallback, useEffect, useRef, useState, type KeyboardEvent} from 'react';

import {useSiteName} from '@/hooks/useLayout';
import type {AssistantConfig} from '@/features/assistant/api';

import {MessageInput} from '../chat/MessageInput';
import {MessageList} from '../chat/MessageList';
import {useAssistantChat} from '../chat/useAssistantChat';
import {useAssistantConfig} from './useAssistantConfig';
import {useLauncherYield} from './useLauncherYield';

import './AssistantWidget.css';

const ChatIcon = () => (
  <svg className="itg-assistant__launcher-icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M4 4h16a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H8l-5 4V6a2 2 0 0 1 1-2z" />
  </svg>
);

interface AssistantPanelProps {
  config: AssistantConfig;
  chat: ReturnType<typeof useAssistantChat>;
  onClose: () => void;
}

const AssistantPanel = ({config, chat, onClose}: AssistantPanelProps) => {
  const siteName = useSiteName();
  const {state, disabled, send, handleRetry, handleNewConversation} = chat;
  const unavailableMessage = !config.enabled ? config.unavailable_message : state.unavailable;
  const showStarters = state.messages.length === 0 && config.starter_questions.length > 0;
  const panelRef = useRef<HTMLDivElement>(null);

  // Move focus into the dialog when it opens: the message box, or the panel itself
  // when the input is disabled.
  useEffect(() => {
    const panel = panelRef.current;
    const textarea = panel?.querySelector<HTMLTextAreaElement>('textarea:not(:disabled)');
    (textarea ?? panel)?.focus();
  }, []);

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape') {
      event.stopPropagation();
      onClose();
    }
  };

  return (
    <div
      className="itg-assistant__panel"
      role="dialog"
      aria-label="Chat assistant"
      aria-modal="false"
      tabIndex={-1}
      ref={panelRef}
      onKeyDown={handleKeyDown}
    >
      <div className="itg-assistant__header">
        <h2 className="itg-assistant__title">Ask {siteName}</h2>
        <div className="itg-assistant__header-actions">
          <button
            type="button"
            className="itg-assistant__new"
            aria-label="Start a new conversation"
            onClick={handleNewConversation}
          >
            New
          </button>
          <button
            type="button"
            className="itg-assistant__close"
            aria-label="Close chat assistant"
            onClick={onClose}
          >
            ×
          </button>
        </div>
      </div>

      {disabled ? (
        <div className="itg-assistant__messages">
          <div className="itg-assistant__unavailable" role="status">
            {/* On the disabled branch unavailableMessage is always set:
                either config.unavailable_message (!enabled) or state.unavailable. */}
            {unavailableMessage ?? config.unavailable_message}
          </div>
        </div>
      ) : (
        <MessageList
          welcomeMessage={config.welcome_message}
          messages={state.messages}
          starterQuestions={config.starter_questions}
          showStarters={showStarters}
          loading={state.loading}
          error={state.error}
          startersDisabled={state.loading}
          onStarterSelect={(question) => void send(question)}
          onRetry={handleRetry}
        />
      )}

      <MessageInput
        maxChars={config.max_message_chars}
        disabled={disabled || state.loading}
        onSend={(text) => void send(text)}
      />
    </div>
  );
};

/**
 * Public floating chat assistant. Mounts as an independent React root; does not
 * depend on the router or app auth providers.
 */
export function AssistantWidget() {
  const [open, setOpen] = useState(false);
  const config = useAssistantConfig();
  const chat = useAssistantChat(config.enabled);
  const rootRef = useRef<HTMLDivElement>(null);
  const dockRef = useRef<HTMLDivElement>(null);
  const launcherRef = useRef<HTMLButtonElement>(null);
  const tucked = useLauncherYield(dockRef, rootRef, !open);

  const handleOpen = useCallback(() => {
    window.dispatchEvent(new Event('i2g-assistant-interaction'));
    setOpen((prev) => !prev);
  }, []);

  const handleClose = useCallback(() => {
    setOpen(false);
    launcherRef.current?.focus();
  }, []);

  return (
    <div className="itg-assistant" ref={rootRef}>
      {open && <AssistantPanel config={config} chat={chat} onClose={handleClose} />}

      {/* The dock keeps the launcher's spot (and is what useLauncherYield measures); the launcher
          tucks into the page gutter while a page control is under that spot. */}
      <div className="itg-assistant__dock" ref={dockRef}>
        <button
          type="button"
          ref={launcherRef}
          className={`itg-assistant__launcher${tucked ? ' is-tucked' : ''}`}
          aria-label="Open chat assistant"
          aria-expanded={open}
          onClick={handleOpen}
        >
          <ChatIcon />
        </button>
      </div>
    </div>
  );
}
