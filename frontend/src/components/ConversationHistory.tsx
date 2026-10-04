import React, { useState, useEffect, useCallback } from "react";
import {
  MessageSquare,
  Clock,
  ChevronRight,
  RefreshCw,
  Coins,
  RotateCcw,
  X,
  User,
  History,
  Plus,
  AlertCircle,
} from "lucide-react";
import type { ConversationMessage, ConversationSummary } from "../types";
import { api } from "../api";
import { FluffyAvatar } from "./FluffyAvatar";

interface ConversationHistoryProps {
  connectionId: string | null;
  currentConversationId?: string;
  refreshTrigger?: number;
  onResumeConversation: (
    conversationId: string,
    messages: ConversationMessage[],
    totalTokens?: number
  ) => void;
  onNewConversation: () => void;
  onClose: () => void;
}

export const ConversationHistory: React.FC<ConversationHistoryProps> = ({
  connectionId,
  currentConversationId,
  refreshTrigger,
  onResumeConversation,
  onNewConversation,
  onClose,
}) => {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Record<string, ConversationMessage[]>>({});
  const [loadingMessages, setLoadingMessages] = useState<string | null>(null);
  const [resumingId, setResumingId] = useState<string | null>(null);

  const loadConversations = useCallback(async () => {
    if (!connectionId) return;
    setIsLoading(true);
    setError(null);
    try {
      const data = await api.getConversations(connectionId);
      setConversations(data);
    } catch (err: any) {
      console.error("Failed to load conversations:", err);
      setError(err?.message || "Failed to load conversations");
    } finally {
      setIsLoading(false);
    }
  }, [connectionId]);

  useEffect(() => {
    loadConversations();
  }, [loadConversations, refreshTrigger]);

  const toggleExpand = async (convId: string) => {
    if (expandedId === convId) {
      setExpandedId(null);
      return;
    }
    setExpandedId(convId);
    if (!messages[convId]) {
      setLoadingMessages(convId);
      try {
        const msgs = await api.getConversationMessages(convId);
        setMessages((prev) => ({ ...prev, [convId]: msgs }));
      } catch {
        /* silently fail */
      } finally {
        setLoadingMessages(null);
      }
    }
  };

  const handleResume = async (conv: ConversationSummary) => {
    setResumingId(conv.id);
    try {
      let msgs = messages[conv.id];
      if (!msgs) {
        msgs = await api.getConversationMessages(conv.id);
        setMessages((prev) => ({ ...prev, [conv.id]: msgs }));
      }
      onResumeConversation(conv.id, msgs, conv.total_tokens);
    } catch (err) {
      console.error("Failed to load messages for resume:", err);
    } finally {
      setResumingId(null);
    }
  };

  const formatRelative = (dateStr: string) => {
    const diff = Date.now() - new Date(dateStr).getTime();
    const mins = Math.floor(diff / 60000);
    if (mins < 1) return "just now";
    if (mins < 60) return `${mins}m ago`;
    const hrs = Math.floor(mins / 60);
    if (hrs < 24) return `${hrs}h ago`;
    const days = Math.floor(hrs / 24);
    if (days < 7) return `${days}d ago`;
    return new Date(dateStr).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  };

  const truncate = (text: string, max = 120) =>
    text.length > max ? text.slice(0, max) + "…" : text;

  const cleanSummary = (text: string) => {
    if (!text) return "";
    return text
      .replace(/^[\s*-]+/, "")
      .replace(/\*\*(.*?)\*\*/g, "$1")
      .replace(/^(User Goal|Goal|Summary):\s*/i, "")
      .trim();
  };

  return (
    <div className="conv-history-panel">
      {/* Header */}
      <div className="conv-history-header">
        <div className="conv-history-title">
          <History size={16} className="text-indigo-400" />
          <span>Conversation History</span>
          <span className="conv-history-count">{conversations.length}</span>
        </div>
        <div className="conv-history-header-actions">
          <button
            className="btn-icon-subtle"
            onClick={loadConversations}
            disabled={isLoading}
            title="Refresh history"
          >
            <RefreshCw size={13} className={isLoading ? "spin-icon" : ""} />
          </button>
          <button className="btn-icon-subtle" onClick={onClose} title="Close history">
            <X size={14} />
          </button>
        </div>
      </div>

      {/* New conversation action button */}
      <div className="conv-history-actions-bar">
        <button
          className="btn-new-conversation-primary"
          onClick={onNewConversation}
          title="Start a new conversation"
        >
          <Plus size={14} />
          <span>New Conversation</span>
        </button>
      </div>

      {/* List */}
      <div className="conv-history-list">
        {error ? (
          <div className="conv-history-empty conv-history-error">
            <AlertCircle size={24} className="text-amber-400" />
            <p>Could not load history</p>
            <span>{error}</span>
            <button className="btn-secondary btn-sm" onClick={loadConversations}>
              Retry
            </button>
          </div>
        ) : isLoading && conversations.length === 0 ? (
          <div className="conv-history-empty">
            <RefreshCw size={20} className="spin-icon text-indigo-400" />
            <span>Loading history...</span>
          </div>
        ) : conversations.length === 0 ? (
          <div className="conv-history-empty">
            <MessageSquare size={28} className="text-slate-600" />
            <p>No conversations yet</p>
            <span>Start chatting to build your history.</span>
          </div>
        ) : (
          conversations.map((conv) => {
            const isActive = conv.id === currentConversationId;
            const isExpanded = expandedId === conv.id;
            const convMsgs = messages[conv.id] || [];

            return (
              <div
                key={conv.id}
                className={`conv-history-item ${isActive ? "conv-item-active" : ""}`}
              >
                {/* Item Header */}
                <div
                  className="conv-item-header"
                  onClick={() => toggleExpand(conv.id)}
                >
                  <div className="conv-item-meta">
                    <div className="conv-item-top-row">
                      <Clock size={11} className="text-slate-500 shrink-0" />
                      <span className="conv-item-time">{formatRelative(conv.updated_at)}</span>
                      {isActive && (
                        <span className="conv-item-current-badge">Current</span>
                      )}
                      {conv.total_tokens > 0 && (
                        <span className="conv-item-tokens">
                          <Coins size={10} />
                          {conv.total_tokens.toLocaleString()}
                        </span>
                      )}
                    </div>
                    <p className="conv-item-summary">
                      {conv.summary
                        ? truncate(cleanSummary(conv.summary))
                        : <em className="text-slate-500">No summary yet</em>}
                    </p>
                  </div>
                  <ChevronRight
                    size={13}
                    className={`conv-item-chevron ${isExpanded ? "chevron-open" : ""}`}
                  />
                </div>

                {/* Expanded messages preview */}
                {isExpanded && (
                  <div className="conv-item-messages">
                    {loadingMessages === conv.id ? (
                      <div className="conv-msgs-loading">
                        <RefreshCw size={12} className="spin-icon" />
                        <span>Loading messages...</span>
                      </div>
                    ) : convMsgs.length === 0 ? (
                      <p className="conv-msgs-empty">No messages recorded.</p>
                    ) : (
                      <>
                        {convMsgs.slice(0, 6).map((m) => (
                          <div
                            key={m.id}
                            className={`conv-msg-row conv-msg-${m.role}`}
                          >
                            <span className="conv-msg-icon">
                              {m.role === "user" ? (
                                <User size={10} />
                              ) : (
                                <FluffyAvatar state="idle" size={14} />
                              )}
                            </span>
                            <p className="conv-msg-content">
                              {truncate(m.content, 180)}
                            </p>
                          </div>
                        ))}
                        {convMsgs.length > 6 && (
                          <p className="conv-msgs-more">
                            +{convMsgs.length - 6} more messages
                          </p>
                        )}
                      </>
                    )}

                    {/* Resume Button */}
                    {!isActive && (
                      <button
                        className="btn-resume-conv"
                        onClick={() => handleResume(conv)}
                        disabled={resumingId === conv.id}
                      >
                        {resumingId === conv.id ? (
                          <><RefreshCw size={12} className="spin-icon" /><span>Loading...</span></>
                        ) : (
                          <><RotateCcw size={12} /><span>Resume this conversation</span></>
                        )}
                      </button>
                    )}
                    {isActive && (
                      <p className="conv-active-note">
                        ✓ This is your current active conversation.
                      </p>
                    )}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
