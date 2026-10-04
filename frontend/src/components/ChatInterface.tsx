import React, { useState, useRef, useEffect, useMemo } from 'react';
import {
  Send,
  User,
  ShieldAlert,
  CheckCircle,
  XCircle,
  RefreshCw,
  ChevronRight,
  TrendingUp,
  History,
  Plus,
} from 'lucide-react';
import type { BusinessContext, ChatMessage } from '../types';

import { MarkdownRenderer } from './MarkdownRenderer';
import { QueryResultsDrawer } from './QueryResultsDrawer';
import { TechnicalDetailsDrawer } from './TechnicalDetailsDrawer';
import { TokenBadge } from './TokenBadge';
import { FluffyAvatar, determineMessageFluffyState } from './FluffyAvatar';
import { AnalyticsCardContainer } from './analytics/AnalyticsCardContainer';

interface ChatInterfaceProps {
  messages: ChatMessage[];
  onSendMessage: (messageText: string) => Promise<void>;
  isLoading: boolean;
  activeConnectionName: string;
  tableNames: string[];
  businessContext?: BusinessContext | null;
  quickPrompts?: string[];
  onStartNewConversation?: () => void;
  onToggleHistory?: () => void;
  showHistory?: boolean;
}

export const ChatInterface: React.FC<ChatInterfaceProps> = ({
  messages,
  onSendMessage,
  isLoading,
  activeConnectionName,
  tableNames,
  businessContext,
  quickPrompts,
  onStartNewConversation,
  onToggleHistory,
  showHistory,
}) => {
  const [inputText, setInputText] = useState('');
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Auto-scroll to bottom on message updates
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isLoading]);

  const handleSend = (text?: string) => {
    const msg = (text ?? inputText).trim();
    if (!msg || isLoading) return;
    onSendMessage(msg);
    if (!text) setInputText('');
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  // Dynamically generated, business-oriented and context-aware quick prompts
  const dynamicPrompts = useMemo(() => {
    if (quickPrompts && quickPrompts.length > 0) {
      return quickPrompts;
    }
    if (businessContext?.quick_prompts && businessContext.quick_prompts.length > 0) {
      return businessContext.quick_prompts;
    }

    const tLower = tableNames.map((t) => t.toLowerCase());
    const hasDept = tLower.some((t) => t.includes('dept'));
    const hasEmp = tLower.some((t) => t.includes('emp'));
    const hasCustomer = tLower.some((t) => t.includes('customer'));
    const hasOrder = tLower.some((t) => t.includes('order') || t.includes('sale'));
    const hasProduct = tLower.some((t) => t.includes('product') || t.includes('item'));

    if (hasDept && hasEmp) {
      return [
        'Give me an overview of the organization and workforce.',
        'Which departments are growing the fastest?',
        'What are our key performance indicators?',
        'Which departments have the largest headcount and highest compensation?',
        'Which areas of the business need attention?',
        'Add a new department called Digital Marketing.',
      ];
    }
    if (hasCustomer || hasOrder || hasProduct) {
      return [
        'How is the company performing this month?',
        'Who are our highest-value customers?',
        'Which products are underperforming?',
        'Find customers who haven\'t purchased recently.',
        'Give me a summary of this quarter’s sales.',
        'What are our key performance indicators?',
      ];
    }

    return [
      'Give me an overview of the business.',
      'What are our key performance indicators?',
      'Who are our highest-value customers?',
      'What changed recently in the business?',
      'Which departments are performing best?',
      'Are there any unusual trends I should know about?',
    ];
  }, [quickPrompts, businessContext, tableNames]);

  return (
    <div className="chat-container">
      {/* Top action toolbar */}
      <div className="chat-header-bar">
        <div className="chat-header-actions-left">
          {!showHistory && onToggleHistory && (
            <button
              className="btn-chat-toolbar-item"
              onClick={onToggleHistory}
              title="Open conversation history"
            >
              <History size={14} className="text-indigo-400" />
              <span>History</span>
            </button>
          )}
          {onStartNewConversation && (
            <button
              className="btn-chat-toolbar-item btn-chat-toolbar-new"
              onClick={onStartNewConversation}
              title="Start a new conversation"
            >
              <Plus size={14} />
              <span>New Conversation</span>
            </button>
          )}
        </div>
        <div className="chat-header-info-right">
          <div className="chat-header-fluffy-status">
            <FluffyAvatar state={isLoading ? 'work' : 'idle'} size={24} interactive />
            <span className="chat-fluffy-status-text">Fluffy: {isLoading ? 'thinking...' : 'ready'}</span>
          </div>
          <span className="chat-conn-status-badge">
            <span className="chat-conn-status-dot" />
            <span className="chat-conn-name">{activeConnectionName || 'Target Database'}</span>
            {businessContext?.domain ? (
              <span className="chat-conn-domain">({businessContext.domain})</span>
            ) : null}
          </span>
        </div>
      </div>

      {/* Message history */}
      <div className="chat-messages-area">
        {messages.length === 0 ? (
          <div className="chat-welcome-state">
            <div className="welcome-avatar-fluffy">
              <FluffyAvatar
                state="wave"
                size={96}
                interactive
                title="Hello! I'm Fluffy, your Assistant. Click me for fun reactions!"
              />
            </div>
            <h2>Executive Operations Studio</h2>
            <p className="welcome-description">
              Connected to <strong>{activeConnectionName || 'your organization'}</strong>
              {businessContext?.domain ? ` (${businessContext.domain})` : ''}.
              Ask any natural business question, analyze company performance, or request organizational updates.
            </p>

            <div className="quick-suggestions-grid">
              <span className="suggestions-title">
                <TrendingUp size={14} className="text-emerald-400" /> Contextual business questions for this organization:
              </span>
              <div className="suggestions-list">
                {dynamicPrompts.map((sug, i) => (
                  <button
                    key={i}
                    onClick={() => handleSend(sug)}
                    className="suggestion-chip"
                  >
                    <span>{sug}</span>
                    <ChevronRight size={13} className="chip-arrow" />
                  </button>
                ))}
              </div>
            </div>
          </div>
        ) : (
          messages.map((msg) => {
            const isUser = msg.sender === 'user';
            const execResult = msg.technical_details?.execution_result;
            const hasTabularData = Boolean(
              execResult &&
              execResult.rows &&
              execResult.rows.length > 0 &&
              execResult.columns &&
              execResult.columns.length > 0
            );

            const hasTechDetails = Boolean(
              !isUser &&
              msg.technical_details &&
              (msg.technical_details.sql ||
               msg.technical_details.safety_report ||
               msg.technical_details.verification_report ||
               msg.technical_details.error ||
               msg.technical_details.execution_result)
            );

            const isApprovalRequired =
              msg.isApprovalPrompt ||
              msg.technical_details?.approval_status === 'pending';

            return (
              <div
                key={msg.id}
                className={`message-row ${isUser ? 'message-user' : 'message-assistant'}`}
              >
                <div className={`message-avatar ${!isUser ? 'message-avatar-fluffy-assistant' : ''}`}>
                  {isUser ? <User size={16} /> : <FluffyAvatar state={determineMessageFluffyState(msg)} size={34} />}
                </div>

                <div className="message-bubble-wrapper">
                  {/* Message Bubble Header */}
                  <div className="message-bubble-header">
                    <span className="sender-name">{isUser ? 'You' : 'Assistant'}</span>
                    <span className="message-timestamp">{msg.timestamp}</span>

                    {/* Token usage badge on assistant response */}
                    {!isUser && msg.token_usage && (
                      <TokenBadge usage={msg.token_usage} compact />
                    )}
                  </div>

                  {/* Unified Message & Analytics Response Container */}
                  <div className={`message-bubble ${!isUser ? 'message-bubble-assistant' : ''}`}>
                    {isUser ? (
                      <p className="user-text">{msg.text}</p>
                    ) : (
                      <>
                        <div className="message-text-content">
                          <MarkdownRenderer content={msg.text} />
                        </div>
                        {msg.analytics_result &&
                          (msg.analytics_result.dataset?.row_count ??
                            msg.analytics_result.dataset?.rows?.length ??
                            0) > 1 && (
                            <AnalyticsCardContainer analytics={msg.analytics_result} />
                          )}
                      </>
                    )}
                  </div>

                  {/* Safety Confirmation Card */}
                  {isApprovalRequired && (
                    <div className="approval-card">
                      <div className="approval-card-header">
                        <ShieldAlert size={18} className="text-amber-400" />
                        <div>
                          <h4>Confirmation Required</h4>
                          <p>
                            This operation modifies or deletes records. Please confirm to execute.
                          </p>
                        </div>
                      </div>

                      <div className="approval-actions">
                        <button
                          onClick={() => handleSend('yes')}
                          disabled={isLoading}
                          className="btn-approve"
                        >
                          <CheckCircle size={15} />
                          <span>Yes, Confirm &amp; Execute</span>
                        </button>
                        <button
                          onClick={() => handleSend('cancel')}
                          disabled={isLoading}
                          className="btn-cancel-action"
                        >
                          <XCircle size={15} />
                          <span>Cancel Operation</span>
                        </button>
                      </div>
                    </div>
                  )}

                  {/* Side-by-Side Drawers: Left = Query Results, Right = Technical Diagnostics */}
                  {!isUser && (hasTabularData || hasTechDetails) && (
                    <div
                      className={`message-drawers-row ${
                        hasTabularData && hasTechDetails ? 'dual-drawers' : 'single-drawer'
                      }`}
                    >
                      {/* Left: Query Results (hidden by default, collapsible like Technical Diagnostics) */}
                      {hasTabularData && execResult && (
                        <QueryResultsDrawer
                          columns={execResult.columns!}
                          rows={execResult.rows!}
                          limit={execResult.pagination?.limit || 50}
                          offset={0}
                          totalCount={execResult.row_count}
                          hasMore={execResult.has_more}
                          onNextPage={() => handleSend('Show the next 50 records')}
                        />
                      )}

                      {/* Right: Technical Diagnostics (hidden by default, collapsible) */}
                      {hasTechDetails && (
                        <TechnicalDetailsDrawer details={msg.technical_details!} />
                      )}
                    </div>
                  )}
                </div>
              </div>
            );
          })
        )}

        {/* Loading typing bubble */}
        {isLoading && (
          <div className="message-row message-assistant message-thinking">
            <div className="message-avatar message-avatar-fluffy-assistant">
              <FluffyAvatar state="thinking" size={34} />
            </div>
            <div className="message-bubble-wrapper">
              <div className="typing-indicator-bubble">
                <RefreshCw size={14} className="spin-icon text-indigo-400" />
                <span>Fluffy is analyzing the datasource &amp; executing...</span>
              </div>
            </div>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* Input area */}
      <div className="chat-input-bar">
        <div className="input-field-wrapper">
          <textarea
            ref={inputRef}
            rows={1}
            value={inputText}
            onChange={(e) => setInputText(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={`Ask a business question or request an organizational change for ${activeConnectionName || 'organization'}... (Enter to send, Shift+Enter for newline)`}
            className="chat-textarea"
            disabled={isLoading}
          />
          <button
            onClick={() => handleSend()}
            disabled={isLoading || !inputText.trim()}
            className="btn-send"
            title="Send query (Enter)"
          >
            <Send size={16} />
          </button>
        </div>
      </div>
    </div>
  );
};
