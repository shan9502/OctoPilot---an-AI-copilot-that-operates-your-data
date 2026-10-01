/**
 * API client services for backend communication
 */

import type {
  BusinessContext,
  Connection,
  ConnectionCreate,
  ConnectionUpdate,
  ConversationMessage,
  ConversationSummary,
  DatabaseProfile,
  InteractionResponse,
  SchemaResponse,
  TableDataResponse,
} from './types';


const BASE_URL = ''; // Uses Vite proxy or relative path

async function request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const url = `${BASE_URL}${endpoint}`;
  const headers = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  };

  const response = await fetch(url, {
    ...options,
    headers,
  });

  if (!response.ok) {
    let errorDetail = `Request failed (${response.status})`;
    try {
      const errJson = await response.json();
      errorDetail = errJson.detail || errJson.message || errorDetail;
    } catch {
      // Ignore parse failure
    }
    throw new Error(errorDetail);
  }

  // Handle 204 No Content
  if (response.status === 204) {
    return {} as T;
  }

  return response.json();
}

export const api = {
  // Connections
  async getConnections(): Promise<Connection[]> {
    return request<Connection[]>('/connections');
  },

  async createConnection(data: ConnectionCreate): Promise<Connection> {
    return request<Connection>('/connections', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  },

  async testConnection(connectionId: string): Promise<{ connection_id: string; success: boolean; message: string }> {
    return request<{ connection_id: string; success: boolean; message: string }>(`/connections/${connectionId}/test`, {
      method: 'POST',
    });
  },

  async discoverSchema(connectionId: string): Promise<SchemaResponse> {
    return request<SchemaResponse>(`/connections/${connectionId}/discover`, {
      method: 'POST',
    });
  },

  async syncDatabase(connectionId: string, deep = false): Promise<any> {
    return request<any>(`/connections/${connectionId}/sync?deep=${deep}`, {
      method: 'POST',
    });
  },

  async getDatabaseProfile(connectionId: string): Promise<DatabaseProfile> {
    return request<DatabaseProfile>(`/connections/${connectionId}/profile`);
  },

  async getBusinessContext(connectionId: string): Promise<BusinessContext> {
    return request<BusinessContext>(`/connections/${connectionId}/business-context`);
  },

  async getQuickPrompts(connectionId: string): Promise<{ connection_id: string; domain: string; prompts: string[] }> {
    return request<{ connection_id: string; domain: string; prompts: string[] }>(`/connections/${connectionId}/quick-prompts`);
  },

  async getSchema(connectionId: string): Promise<SchemaResponse> {
    return request<SchemaResponse>(`/connections/${connectionId}/schema`);
  },

  async getTableData(
    connectionId: string,
    tableName: string,
    limit = 50,
    offset = 0
  ): Promise<TableDataResponse> {
    return request<TableDataResponse>(
      `/connections/${connectionId}/tables/${encodeURIComponent(tableName)}/data?limit=${limit}&offset=${offset}`
    );
  },

  async deleteConnection(connectionId: string): Promise<void> {
    return request<void>(`/connections/${connectionId}`, {
      method: 'DELETE',
    });
  },

  async updateConnection(connectionId: string, data: ConnectionUpdate): Promise<Connection> {
    return request<Connection>(`/connections/${connectionId}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    });
  },

  async reconnect(connectionId: string): Promise<{ success: boolean; message: string }> {
    // Test + rediscover in sequence
    const test = await api.testConnection(connectionId);
    if (test.success) {
      await api.discoverSchema(connectionId);
    }
    return test;
  },

  // Conversations
  async getConversations(connectionId: string, limit = 50): Promise<ConversationSummary[]> {
    return request<ConversationSummary[]>(`/conversations?connection_id=${connectionId}&limit=${limit}`);
  },

  async getConversationMessages(conversationId: string): Promise<ConversationMessage[]> {
    return request<ConversationMessage[]>(`/conversations/${conversationId}/messages`);
  },

  // Interactions (Natural language agent loop)
  async sendInteraction(payload: {
    connection_id: string;
    conversation_id?: string;
    message: string;
  }): Promise<InteractionResponse> {
    return request<InteractionResponse>('/interactions', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
};
