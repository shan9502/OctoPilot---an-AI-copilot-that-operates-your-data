import React, { useState, useEffect, useCallback } from 'react';
import { api } from './api';
import type {
  BusinessContext,
  Connection,
  ChatMessage,
  SchemaResponse,
  InteractionResponse,
  InteractionTokenUsage,
} from './types';

import { Navbar } from './components/Navbar';
import { ChatInterface } from './components/ChatInterface';
import { TableExplorer } from './components/TableExplorer';
import { SchemaInspector } from './components/SchemaInspector';
import { ConnectionModal } from './components/ConnectionModal';
import { ConnectionManager } from './components/ConnectionManager';
import { ConversationHistory } from './components/ConversationHistory';
import type { ConversationMessage } from './types';
import { Database, AlertTriangle, Sparkles } from 'lucide-react';
import './App.css';

export const App: React.FC = () => {
  const [connections, setConnections] = useState<Connection[]>([]);
  const [activeConnectionId, setActiveConnectionId] = useState<string | null>(null);
  const [schema, setSchema] = useState<SchemaResponse | null>(null);
  const [businessContext, setBusinessContext] = useState<BusinessContext | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversationId, setConversationId] = useState<string | undefined>(undefined);
  const [activeTab, setActiveTab] = useState<'chat' | 'tables' | 'schema' | 'connections'>('chat');
  const [isModalOpen, setIsModalOpen] = useState<boolean>(false);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isRefreshingSchema, setIsRefreshingSchema] = useState<boolean>(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [lastTokenUsage, setLastTokenUsage] = useState<InteractionTokenUsage | undefined>(undefined);
  const [showHistory, setShowHistory] = useState<boolean>(false);
  const [historyRefreshKey, setHistoryRefreshKey] = useState<number>(0);

  // 1. Fetch connections on mount
  const loadConnections = useCallback(async () => {
    try {
      const conns = await api.getConnections();
      setConnections(conns);
      if (conns.length > 0 && !activeConnectionId) {
        setActiveConnectionId(conns[0].id);
      }
    } catch (err: any) {
      console.error('Failed to load connections:', err);
      setErrorBanner('Failed to connect to backend server. Make sure the FastAPI server is running on port 8000.');
    }
  }, [activeConnectionId]);

  useEffect(() => {
    loadConnections();
  }, [loadConnections]);

  // 2. Load schema whenever active connection changes
  const loadSchema = useCallback(async (connId: string) => {
    setIsRefreshingSchema(true);
    try {
      const s = await api.getSchema(connId);
      setSchema(s);
      setErrorBanner(null);
    } catch (err: any) {
      // If schema not found, attempt auto-discovery
      try {
        const discovered = await api.discoverSchema(connId);
        setSchema(discovered);
        setErrorBanner(null);
      } catch (discErr: any) {
        setSchema(null);
        setErrorBanner(`Schema not discovered for connection: ${discErr.message || 'Run discovery'}`);
      }
    } finally {
      setIsRefreshingSchema(false);
    }

    // Also load business understanding and context-aware prompts
    try {
      const bc = await api.getBusinessContext(connId);
      setBusinessContext(bc);
    } catch {
      setBusinessContext(null);
    }
  }, []);

  useEffect(() => {
    if (activeConnectionId) {
      loadSchema(activeConnectionId);
      // Reset chat conversation when switching databases
      setMessages([]);
      setConversationId(undefined);
      setLastTokenUsage(undefined);
    }
  }, [activeConnectionId, loadSchema]);

  // Handle user sending message to the agent
  const handleSendMessage = async (text: string) => {
    if (!activeConnectionId) {
      setErrorBanner('Please select or create an active database connection first.');
      return;
    }

    const userMessageId = Math.random().toString(36).substring(2, 9);
    const now = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

    // Append user message immediately
    const userMsg: ChatMessage = {
      id: userMessageId,
      sender: 'user',
      text,
      timestamp: now,
    };

    setMessages((prev) => [...prev, userMsg]);
    setIsLoading(true);
    setErrorBanner(null);

    try {
      const resp: InteractionResponse = await api.sendInteraction({
        connection_id: activeConnectionId,
        conversation_id: conversationId,
        message: text,
      });

      // Update active conversation ID & token usage
      setConversationId(resp.conversation_id);
      if (resp.token_usage) {
        setLastTokenUsage(resp.token_usage);
      }

      // Check if approval is requested
      const isApprovalPrompt =
        resp.technical_details?.approval_status === 'pending' ||
        resp.technical_details?.approval_id !== null && resp.technical_details?.approval_status === 'pending';

      const assistantMsg: ChatMessage = {
        id: Math.random().toString(36).substring(2, 9),
        sender: 'assistant',
        text: resp.response,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        token_usage: resp.token_usage,
        technical_details: resp.technical_details,
        analytics_result: resp.analytics_result || resp.technical_details?.analytics_result,
        isApprovalPrompt,
      };

      setMessages((prev) => [...prev, assistantMsg]);
      setHistoryRefreshKey((k) => k + 1);
    } catch (err: any) {
      const errorMsg: ChatMessage = {
        id: Math.random().toString(36).substring(2, 9),
        sender: 'assistant',
        text: `**Error:** ${err.message || 'The agent encountered an unexpected problem.'}`,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };
      setMessages((prev) => [...prev, errorMsg]);
    } finally {
      setIsLoading(false);
    }
  };

  const handleNewConversation = () => {
    setConversationId(undefined);
    setMessages([]);
    setLastTokenUsage(undefined);
    setActiveTab('chat');
  };

  const handleConnectionCreated = (newConn: Connection) => {
    setConnections((prev) => [newConn, ...prev]);
    setActiveConnectionId(newConn.id);
  };

  const handleConnectionsChanged = (updated: Connection[]) => {
    setConnections(updated);
    // If active connection was removed, pick first remaining
    if (updated.length > 0 && !updated.find((c) => c.id === activeConnectionId)) {
      setActiveConnectionId(updated[0].id);
    } else if (updated.length === 0) {
      setActiveConnectionId(null);
      setSchema(null);
      setMessages([]);
    }
  };

  const handleResumeConversation = (
    newConversationId: string,
    convMessages: ConversationMessage[],
    totalTokens?: number
  ) => {
    // Rebuild the chat message array from stored messages using the ChatMessage shape
    const rebuilt: ChatMessage[] = convMessages.map((m) => {
      let formattedTime = m.created_at;
      try {
        const d = new Date(m.created_at);
        if (!isNaN(d.getTime())) {
          formattedTime = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        }
      } catch {
        // fallback
      }
      return {
        id: m.id,
        sender: m.role as 'user' | 'assistant',
        text: m.content,
        timestamp: formattedTime,
        analytics_result: m.analytics_result,
      };
    });
    setMessages(rebuilt);
    setConversationId(newConversationId);
    if (totalTokens !== undefined && totalTokens > 0) {
      setLastTokenUsage({
        conversation_total: {
          input_tokens: 0,
          output_tokens: 0,
          total_tokens: totalTokens,
        },
        current_interaction: {
          input_tokens: 0,
          output_tokens: 0,
          total_tokens: totalTokens,
        },
        model_calls: [],
      });
    } else {
      setLastTokenUsage(undefined);
    }
    setShowHistory(false);
    setActiveTab('chat');
  };

  const activeConn = connections.find((c) => c.id === activeConnectionId);
  const tableNames = schema?.schema_data?.tables?.map((t) => t.name) || [];

  return (
    <div className="app-container">
      {/* Top Navbar */}
      <Navbar
        connections={connections}
        activeConnectionId={activeConnectionId}
        onSelectConnection={setActiveConnectionId}
        onOpenAddModal={() => setIsModalOpen(true)}
        onRefreshSchema={() => activeConnectionId && loadSchema(activeConnectionId)}
        isRefreshingSchema={isRefreshingSchema}
        activeTab={activeTab}
        onChangeTab={setActiveTab}
        lastTokenUsage={lastTokenUsage}
      />

      {/* Global alert banner if any */}
      {errorBanner && (
        <div className="global-alert-bar">
          <AlertTriangle size={15} />
          <span>{errorBanner}</span>
          <button onClick={() => setErrorBanner(null)} className="alert-dismiss">
            &times;
          </button>
        </div>
      )}

      {/* Main Content Viewport */}
      <main className="app-main-viewport">
        {connections.length === 0 ? (
          <div className="no-connections-hero">
            <div className="hero-icon-container">
              <Database size={48} className="text-indigo-400" />
            </div>
            <h1>Autonomous Database Studio</h1>
            <p className="hero-subtitle">
              Interact with your databases through natural conversation. Execute safe CRUD operations,
              inspect schemas, and view real-time query results with built-in safety guardrails.
            </p>
            <button onClick={() => setIsModalOpen(true)} className="btn-primary btn-lg">
              <Sparkles size={18} />
              <span>Connect Your First Database</span>
            </button>
          </div>
        ) : (
          <>
            {activeTab === 'chat' && (
              <div className="chat-with-history-layout">
                {/* Slide-in history panel (on the left) */}
                {showHistory && (
                  <ConversationHistory
                    connectionId={activeConnectionId}
                    currentConversationId={conversationId}
                    refreshTrigger={historyRefreshKey}
                    onResumeConversation={handleResumeConversation}
                    onNewConversation={handleNewConversation}
                    onClose={() => setShowHistory(false)}
                  />
                )}
                
                <ChatInterface
                  messages={messages}
                  onSendMessage={handleSendMessage}
                  isLoading={isLoading}
                  activeConnectionName={activeConn?.name || 'Target Database'}
                  tableNames={tableNames}
                  businessContext={businessContext}
                  quickPrompts={businessContext?.quick_prompts}
                  onStartNewConversation={handleNewConversation}
                  onToggleHistory={() => setShowHistory((prev) => !prev)}
                  showHistory={showHistory}
                />
              </div>
            )}

            {activeTab === 'tables' && (
              <TableExplorer
                connectionId={activeConnectionId}
                tableNames={tableNames}
                onSchemaDiscovered={() => activeConnectionId && loadSchema(activeConnectionId)}
              />
            )}

            {activeTab === 'schema' && (
              <SchemaInspector
                schemaData={schema?.schema_data || null}
                connectionName={activeConn?.name || 'Database'}
                connectionId={activeConnectionId}
                onRunDiscovery={async () => {
                  if (activeConnectionId) await loadSchema(activeConnectionId);
                }}
              />
            )}

            {activeTab === 'connections' && (
              <ConnectionManager
                connections={connections}
                activeConnectionId={activeConnectionId}
                onSelectConnection={setActiveConnectionId}
                onOpenAddModal={() => setIsModalOpen(true)}
                onConnectionsChanged={handleConnectionsChanged}
              />
            )}
          </>
        )}
      </main>

      {/* Connection Modal */}
      <ConnectionModal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        onConnectionCreated={handleConnectionCreated}
      />
    </div>
  );
};

export default App;
