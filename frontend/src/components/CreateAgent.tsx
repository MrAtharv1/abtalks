import React, { useState, useEffect } from 'react';
import { endpoints } from '../api/endpoints';
import type {
  AgentInitRequest,
  AgentSummaryResponse,
  ProviderConfig,
} from '../types/backend';

interface CreateAgentProps {
  onInit: (req: AgentInitRequest) => Promise<void>;
  isInitializing: boolean;
  onEnableDemo?: () => void;
  onSelectAgent?: (agentId: string) => void;
}

const PROVIDER_OPTIONS = [
  { value: '', label: 'Server Default' },
  { value: 'groq', label: 'Groq (Llama / Mixtral)' },
  { value: 'openai', label: 'OpenAI (GPT-4o)' },
  { value: 'gemini', label: 'Google Gemini' },
  { value: 'anthropic', label: 'Anthropic Claude' },
  { value: 'openrouter', label: 'OpenRouter (100+ Models)' },
  { value: 'together', label: 'Together AI' },
  { value: 'ollama', label: 'Ollama (Local)' },
  { value: 'huggingface', label: 'HuggingFace Inference' },
  { value: 'custom', label: 'Custom OpenAI-Compatible URL' },
];

const DEFAULT_MODELS: Record<string, string> = {
  groq: 'llama-3.3-70b-versatile',
  openai: 'gpt-4o-mini',
  gemini: 'gemini-2.5-flash',
  anthropic: 'claude-3-5-sonnet-latest',
  openrouter: 'openai/gpt-4o-mini',
  together: 'meta-llama/Llama-3.3-70B-Instruct-Turbo',
  ollama: 'llama3.1',
  huggingface: 'Qwen/Qwen2.5-72B-Instruct',
  custom: 'gpt-4o-mini',
};

function CreateAgent({ onInit, isInitializing, onEnableDemo, onSelectAgent }: CreateAgentProps) {
  const [name, setName] = useState('');
  const [domain, setDomain] = useState('');
  const [showAdvanced, setShowAdvanced] = useState(false);

  const [llmProvider, setLlmProvider] = useState('');
  const [llmModel, setLlmModel] = useState('');
  const [llmApiKey, setLlmApiKey] = useState('');
  const [llmBaseUrl, setLlmBaseUrl] = useState('');
  const [imageMode, setImageMode] = useState<'auto' | 'always' | 'off'>('auto');

  const [serverConfig, setServerConfig] = useState<ProviderConfig | null>(null);
  const [existingAgents, setExistingAgents] = useState<AgentSummaryResponse[]>([]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    endpoints.getProviderConfig().then(setServerConfig).catch(() => {});
    endpoints.listAgents().then(setExistingAgents).catch(() => {});
  }, []);

  const handleProviderChange = (val: string) => {
    setLlmProvider(val);
    if (val) {
      const serverDefaults = serverConfig?.default_models || DEFAULT_MODELS;
      setLlmModel(serverDefaults[val] || DEFAULT_MODELS[val] || '');
      if (val === 'ollama') {
        setLlmBaseUrl('http://localhost:11434/v1/chat/completions');
      } else if (val !== 'custom') {
        setLlmBaseUrl('');
      }
    } else {
      setLlmModel('');
      setLlmBaseUrl('');
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !domain.trim()) return;
    setErrorMsg(null);
    try {
      const hasCustomConfig = Boolean(llmProvider || llmModel.trim() || llmApiKey.trim() || llmBaseUrl.trim() || imageMode !== 'auto');
      await onInit({
        persona: { name: name.trim(), domain: domain.trim() },
        config: hasCustomConfig
          ? {
              llm_provider: llmProvider || null,
              llm_model: llmModel.trim() || null,
              llm_api_key: llmApiKey.trim() || null,
              llm_base_url: llmBaseUrl.trim() || null,
              image_mode: imageMode,
            }
          : { image_mode: imageMode },
      });
    } catch (err: any) {
      setErrorMsg(err?.message || 'Failed to create agent');
    }
  };

  const disabled = isInitializing || !name.trim() || !domain.trim();

  const inputStyle: React.CSSProperties = {
    display: 'block',
    width: '100%',
    padding: '9px 12px',
    fontSize: 13,
    color: 'var(--color-text)',
    background: isInitializing ? 'var(--color-bg-subtle)' : 'var(--color-bg)',
    border: '1px solid var(--color-border)',
    borderRadius: 8,
    outline: 'none',
    fontFamily: 'inherit',
    transition: 'border-color 0.15s',
  };

  return (
    <div style={{
      minHeight: '100dvh',
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'center',
      justifyContent: 'center',
      padding: '32px 20px',
      background: 'var(--color-bg)',
    }}>
      {/* Wordmark */}
      <div style={{ marginBottom: 40, textAlign: 'center' }}>
        <p style={{
          fontSize: 11,
          letterSpacing: '0.15em',
          textTransform: 'uppercase',
          color: 'var(--color-text-tertiary)',
          marginBottom: 10,
          fontWeight: 500,
        }}>
          Autonomous AI Research Agent
        </p>
        <h1 style={{
          fontSize: 'clamp(36px, 6vw, 54px)',
          fontWeight: 600,
          letterSpacing: '-0.03em',
          color: 'var(--color-text)',
          lineHeight: 1.1,
        }}>
          THREAD
        </h1>
      </div>

      {/* Form card */}
      <div style={{
        width: '100%',
        maxWidth: 440,
        background: 'var(--color-bg)',
        border: '1px solid var(--color-border)',
        borderRadius: 12,
        padding: '28px 26px',
      }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 4 }}>
          <p style={{
            fontSize: 17,
            fontWeight: 600,
            color: 'var(--color-text)',
            letterSpacing: '-0.02em',
          }}>
            Create your agent
          </p>
          {serverConfig && (
            <span style={{
              fontSize: 10,
              fontWeight: 600,
              padding: '3px 8px',
              borderRadius: 12,
              background: 'var(--color-bg-subtle)',
              border: '1px solid var(--color-border)',
              color: 'var(--color-text-secondary)',
            }}>
              {serverConfig.provider} · {serverConfig.model.split('/').pop()}
            </span>
          )}
        </div>
        <p style={{
          fontSize: 13,
          color: 'var(--color-text-secondary)',
          marginBottom: 22,
          lineHeight: 1.5,
        }}>
          Once initialized, your agent researches autonomously across cycles.
        </p>

        {errorMsg && (
          <div style={{
            marginBottom: 16,
            padding: '10px 12px',
            borderRadius: 8,
            background: '#fef2f2',
            border: '1px solid #fecaca',
            color: '#991b1b',
            fontSize: 12,
          }}>
            {errorMsg}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          {/* Name */}
          <div style={{ marginBottom: 16 }}>
            <label style={{
              display: 'block',
              fontSize: 12,
              fontWeight: 600,
              color: 'var(--color-text)',
              marginBottom: 6,
            }}>
              Name
            </label>
            <input
              id="agent-name"
              type="text"
              value={name}
              onChange={e => setName(e.target.value)}
              placeholder="e.g. Ada"
              disabled={isInitializing}
              autoFocus
              style={{ ...inputStyle, fontSize: 14 }}
              onFocus={e => { e.target.style.borderColor = 'var(--color-text)'; }}
              onBlur={e  => { e.target.style.borderColor = 'var(--color-border)'; }}
            />
          </div>

          {/* Domain */}
          <div style={{ marginBottom: 18 }}>
            <label style={{
              display: 'block',
              fontSize: 12,
              fontWeight: 600,
              color: 'var(--color-text)',
              marginBottom: 6,
            }}>
              Domain
            </label>
            <input
              id="agent-domain"
              type="text"
              value={domain}
              onChange={e => setDomain(e.target.value)}
              placeholder="e.g. AI Safety & Alignment"
              disabled={isInitializing}
              style={{ ...inputStyle, fontSize: 14 }}
              onFocus={e => { e.target.style.borderColor = 'var(--color-text)'; }}
              onBlur={e  => { e.target.style.borderColor = 'var(--color-border)'; }}
            />
          </div>

          {/* Expandable Model / Multi-Agent / Image Settings */}
          <div style={{ marginBottom: 22 }}>
            <button
              type="button"
              id="toggle-advanced-config"
              onClick={() => setShowAdvanced(!showAdvanced)}
              style={{
                background: 'none',
                border: 'none',
                padding: '4px 0',
                fontSize: 12,
                fontWeight: 600,
                color: 'var(--color-text-secondary)',
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                gap: 6,
                fontFamily: 'inherit',
              }}
            >
              <span>{showAdvanced ? '▾' : '▸'}</span>
              <span>Model Provider & Visual Settings</span>
              <span style={{ fontSize: 11, fontWeight: 400, color: 'var(--color-text-tertiary)' }}>
                ({llmProvider || 'default'} · img: {imageMode})
              </span>
            </button>

            {showAdvanced && (
              <div style={{
                marginTop: 10,
                padding: '14px',
                background: 'var(--color-bg-subtle)',
                border: '1px solid var(--color-border)',
                borderRadius: 9,
                display: 'flex',
                flexDirection: 'column',
                gap: 12,
              }}>
                <div>
                  <label style={{ display: 'block', fontSize: 11, fontWeight: 600, color: 'var(--color-text-secondary)', marginBottom: 4 }}>
                    LLM Provider (use any agent backend)
                  </label>
                  <select
                    id="agent-provider-select"
                    value={llmProvider}
                    onChange={e => handleProviderChange(e.target.value)}
                    disabled={isInitializing}
                    style={inputStyle}
                  >
                    {PROVIDER_OPTIONS.map(opt => (
                      <option key={opt.value} value={opt.value}>{opt.label}</option>
                    ))}
                  </select>
                </div>

                {(llmProvider !== '' || llmModel) && (
                  <>
                    <div>
                      <label style={{ display: 'block', fontSize: 11, fontWeight: 600, color: 'var(--color-text-secondary)', marginBottom: 4 }}>
                        Model ID
                      </label>
                      <input
                        id="agent-model-input"
                        type="text"
                        value={llmModel}
                        onChange={e => setLlmModel(e.target.value)}
                        placeholder={DEFAULT_MODELS[llmProvider] || 'Model name'}
                        disabled={isInitializing}
                        style={inputStyle}
                      />
                    </div>

                    {llmProvider !== 'ollama' && (
                      <div>
                        <label style={{ display: 'block', fontSize: 11, fontWeight: 600, color: 'var(--color-text-secondary)', marginBottom: 4 }}>
                          API Key {serverConfig?.provider === llmProvider ? '(optional — uses server key if blank)' : '(required for this provider)'}
                        </label>
                        <input
                          id="agent-apikey-input"
                          type="password"
                          value={llmApiKey}
                          onChange={e => setLlmApiKey(e.target.value)}
                          placeholder="sk-... / AIza... / gsk_..."
                          disabled={isInitializing}
                          style={inputStyle}
                        />
                      </div>
                    )}

                    {(llmProvider === 'custom' || llmProvider === 'ollama') && (
                      <div>
                        <label style={{ display: 'block', fontSize: 11, fontWeight: 600, color: 'var(--color-text-secondary)', marginBottom: 4 }}>
                          Base Endpoint URL
                        </label>
                        <input
                          id="agent-baseurl-input"
                          type="text"
                          value={llmBaseUrl}
                          onChange={e => setLlmBaseUrl(e.target.value)}
                          placeholder="https://.../v1/chat/completions"
                          disabled={isInitializing}
                          style={inputStyle}
                        />
                      </div>
                    )}
                  </>
                )}

                <div>
                  <label style={{ display: 'block', fontSize: 11, fontWeight: 600, color: 'var(--color-text-secondary)', marginBottom: 4 }}>
                    Post Illustrations
                  </label>
                  <select
                    id="agent-imagemode-select"
                    value={imageMode}
                    onChange={e => setImageMode(e.target.value as 'auto' | 'always' | 'off')}
                    disabled={isInitializing}
                    style={inputStyle}
                  >
                    <option value="auto">Smart — generate only if post needs a visual (recommended)</option>
                    <option value="always">Always generate visual with every post</option>
                    <option value="off">Off — text-only posts</option>
                  </select>
                </div>
              </div>
            )}
          </div>

          {/* Submit */}
          <button
            id="create-agent-btn"
            type="submit"
            disabled={disabled}
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: 8,
              width: '100%',
              padding: '10px 16px',
              fontSize: 14,
              fontWeight: 600,
              color: disabled ? 'var(--color-text-tertiary)' : '#fff',
              background: disabled ? 'var(--color-bg-muted)' : 'var(--color-text)',
              border: '1px solid transparent',
              borderRadius: 8,
              cursor: disabled ? 'not-allowed' : 'pointer',
              fontFamily: 'inherit',
              letterSpacing: '-0.01em',
              transition: 'background 0.15s, opacity 0.15s',
            }}
          >
            {isInitializing ? (
              <>
                <Spinner />
                Creating agent…
              </>
            ) : (
              'Create Agent →'
            )}
          </button>

          {onEnableDemo && (
            <>
              <div style={{
                display: 'flex',
                alignItems: 'center',
                margin: '20px 0 14px',
                gap: 12,
              }}>
                <div style={{ flex: 1, height: 1, background: 'var(--color-border)' }} />
                <span style={{
                  fontSize: 10,
                  fontWeight: 600,
                  color: 'var(--color-text-tertiary)',
                  textTransform: 'uppercase',
                  letterSpacing: '0.08em',
                }}>
                  or bypass cold start
                </span>
                <div style={{ flex: 1, height: 1, background: 'var(--color-border)' }} />
              </div>

              <button
                id="explore-demo-btn"
                type="button"
                onClick={onEnableDemo}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: 8,
                  width: '100%',
                  padding: '10px 14px',
                  fontSize: 13,
                  fontWeight: 600,
                  color: 'var(--color-text)',
                  background: 'var(--color-bg-subtle)',
                  border: '1px solid var(--color-border)',
                  borderRadius: 8,
                  cursor: 'pointer',
                  fontFamily: 'inherit',
                  letterSpacing: '-0.01em',
                  transition: 'background 0.15s, border-color 0.15s',
                }}
              >
                <span style={{ color: '#8b5cf6', fontSize: 14 }}>⚡</span>
                Explore Live Demo Trace (Instant)
              </button>
            </>
          )}
        </form>
      </div>

      {/* Existing agents quick switcher */}
      {onSelectAgent && existingAgents.length > 0 && (
        <div style={{
          width: '100%',
          maxWidth: 440,
          marginTop: 18,
          background: 'var(--color-bg)',
          border: '1px solid var(--color-border)',
          borderRadius: 12,
          padding: '14px 18px',
        }}>
          <p style={{
            fontSize: 11,
            fontWeight: 600,
            textTransform: 'uppercase',
            letterSpacing: '0.06em',
            color: 'var(--color-text-tertiary)',
            marginBottom: 10,
          }}>
            Saved Agents ({existingAgents.length})
          </p>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, maxHeight: 160, overflowY: 'auto' }}>
            {existingAgents.slice(0, 6).map(a => (
              <button
                key={a.id}
                type="button"
                onClick={() => onSelectAgent(a.id)}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  padding: '8px 10px',
                  borderRadius: 8,
                  border: '1px solid var(--color-border)',
                  background: 'var(--color-bg-subtle)',
                  cursor: 'pointer',
                  textAlign: 'left',
                  fontFamily: 'inherit',
                }}
              >
                <div>
                  <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--color-text)' }}>
                    {a.persona.name}
                  </div>
                  <div style={{ fontSize: 11, color: 'var(--color-text-secondary)' }}>
                    {a.persona.domain} · {a.llm_provider || 'default'}
                  </div>
                </div>
                <span style={{ fontSize: 11, color: 'var(--color-text-tertiary)' }}>
                  {a.total_posts} posts →
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      <p style={{
        marginTop: 22,
        fontSize: 12,
        color: 'var(--color-text-tertiary)',
        textAlign: 'center',
        maxWidth: 340,
        lineHeight: 1.5,
      }}>
        Run multiple independent research agents across Groq, OpenAI, Gemini, Claude, OpenRouter, or local Ollama.
      </p>
    </div>
  );
}

function Spinner() {
  return (
    <svg
      width="14" height="14"
      viewBox="0 0 14 14"
      fill="none"
      style={{ animation: 'spin-smooth 0.7s linear infinite', flexShrink: 0 }}
    >
      <circle cx="7" cy="7" r="5.5" stroke="currentColor" strokeWidth="1.5" strokeOpacity="0.25" />
      <path d="M12.5 7A5.5 5.5 0 0 0 7 1.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}

export { CreateAgent, Spinner };
