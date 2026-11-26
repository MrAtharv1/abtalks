import { fetchApi } from './client';
import type {
  AgentInitRequest,
  AgentInitResponse,
  AgentConfigInput,
  AgentConfigSummary,
  AgentSummaryResponse,
  FeedResponse,
  AgentStatus,
  WorkspaceResponse,
  ProviderConfig,
} from '../types/backend';

export const endpoints = {
  listAgents: () =>
    fetchApi<AgentSummaryResponse[]>('/api/agent/list'),

  initAgent: (data: AgentInitRequest) =>
    fetchApi<AgentInitResponse>('/api/agent/init', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  updateAgentConfig: (agentId: string, config: AgentConfigInput) =>
    fetchApi<AgentConfigSummary>(`/api/agent/${agentId}/config`, {
      method: 'PATCH',
      body: JSON.stringify(config),
    }),

  startAgent: (agentId: string) =>
    fetchApi<{ status: string }>(`/api/agent/${agentId}/start`, {
      method: 'POST',
    }),

  stopAgent: (agentId: string) =>
    fetchApi<{ status: string }>(`/api/agent/${agentId}/stop`, {
      method: 'POST',
    }),

  getFeed: (agentId: string) =>
    fetchApi<FeedResponse>(`/api/agent/feed?agentId=${agentId}`),

  getStatus: (agentId: string) =>
    fetchApi<AgentStatus>(`/api/agent/status?agentId=${agentId}`),

  getWorkspace: (agentId: string) =>
    fetchApi<WorkspaceResponse>(`/api/agent/${agentId}/workspace`),

  getProviderConfig: () =>
    fetchApi<ProviderConfig>('/api/agent/config/providers'),
};
