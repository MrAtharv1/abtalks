import { useState, useEffect } from 'react';
import { StatusBadge } from './StatusBadge';
import { FeedPanel } from './FeedPanel';
import { WorkspacePanel } from './WorkspacePanel';
import { Spinner } from './CreateAgent';
import { endpoints } from '../api/endpoints';
import type { AgentStatus, WorkspaceResponse, FeedResponse, AgentSummaryResponse } from '../types/backend';

type Tab = 'feed' | 'workspace';

interface AgentWorkspaceProps {
  agentId:        string;
  status:         AgentStatus | null;
  workspace:      WorkspaceResponse | null;
  feed:           FeedResponse | null;
  error:          string | null;
  isStarting:     boolean;
  isStopping:     boolean;
  isDemoMode?:    boolean;
  onStart:        () => void;
  onStop:         () => void;
  onReset:        () => void;
  onSelectAgent?: (agentId: string) => void;
  onRefresh?:     () => void;
  onExitDemo?:    () => void;
}

export function AgentWorkspace({
  agentId, status, workspace, feed, error,
  isStarting, isStopping, isDemoMode, onStart, onStop, onReset, onSelectAgent, onRefresh, onExitDemo,
}: AgentWorkspaceProps) {
  const [tab, setTab] = useState<Tab>('feed');
  const [showMenu, setShowMenu] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [agentsList, setAgentsList] = useState<AgentSummaryResponse[]>([]);

  const [editProvider, setEditProvider] = useState('');
  const [editModel, setEditModel] = useState('');
  const [editApiKey, setEditApiKey] = useState('');
  const [editBaseUrl, setEditBaseUrl] = useState('');
  const [editImageMode, setEditImageMode] = useState<'auto' | 'always' | 'off'>('auto');
  const [isSavingConfig, setIsSavingConfig] = useState(false);

  useEffect(() => {
    if (!isDemoMode && showMenu) {
      endpoints.listAgents().then(setAgentsList).catch(() => {});
    }
  }, [isDemoMode, showMenu]);

  const openSettingsModal = () => {
    setShowMenu(false);
    setEditProvider(workspace?.runtime_config?.llm_provider || '');
    setEditModel(workspace?.runtime_config?.llm_model || '');
    setEditBaseUrl(workspace?.runtime_config?.llm_base_url || '');
    setEditApiKey('');
    setEditImageMode((workspace?.runtime_config?.image_mode as 'auto' | 'always' | 'off') || 'auto');
    setShowSettings(true);
  };

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isDemoMode) return;
    setIsSavingConfig(true);
    try {
      await endpoints.updateAgentConfig(agentId, {
        llm_provider: editProvider || null,
        llm_model: editModel.trim() || null,
        llm_base_url: editBaseUrl.trim() || null,
        ...(editApiKey.trim() ? { llm_api_key: editApiKey.trim() } : {}),
        image_mode: editImageMode,
      });
      setShowSettings(false);
      onRefresh?.();
    } finally {
      setIsSavingConfig(false);
    }
  };

  const isActive  = status?.status === 'ACTIVE';
  const runtimeState = status?.state ?? '';
  const dbStatus     = status?.status ?? 'STOPPED';

  const personaName   = workspace?.persona?.name   ?? '';
  const personaDomain = workspace?.persona?.domain  ?? '';

  // Loading state — workspace not yet fetched
  if (!workspace || !status) {
    if (error) {
      return (
        <div style={{
          minHeight: '100dvh',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          background: 'var(--color-bg)',
          padding: 24,
        }}>
          <div style={{
            maxWidth: 420,
            width: '100%',
            textAlign: 'center',
            background: 'var(--color-bg)',
            border: '1px solid var(--color-border)',
            borderRadius: 12,
            padding: '32px 24px',
          }}>
            <div style={{ fontSize: 32, marginBottom: 12 }}>⚠️</div>
            <h2 style={{ fontSize: 16, fontWeight: 600, color: 'var(--color-text)', marginBottom: 8 }}>
              Agent Session Expired
            </h2>
            <p style={{ fontSize: 13, color: 'var(--color-text-secondary)', lineHeight: 1.5, marginBottom: 20 }}>
              The server returned an error ({error}). If the backend was redeployed or restarted, the previous in-memory session was cleared.
            </p>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <button
                type="button"
                onClick={onReset}
                style={{
                  width: '100%',
                  padding: '10px 16px',
                  fontSize: 13,
                  fontWeight: 600,
                  color: '#ffffff',
                  background: 'var(--color-text)',
                  border: 'none',
                  borderRadius: 8,
                  cursor: 'pointer',
                  fontFamily: 'inherit',
                }}
              >
                Create New Agent →
              </button>
            </div>
          </div>
        </div>
      );
    }

    return (
      <div style={{
        minHeight: '100dvh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: 'var(--color-bg)',
      }}>
        <div style={{ textAlign: 'center' }}>
          <div style={{ marginBottom: 16 }}>
            <Spinner />
          </div>
          <p style={{ fontSize: 13, color: 'var(--color-text-secondary)' }}>
            Loading workspace…
          </p>
        </div>
      </div>
    );
  }

  return (
    <div style={{
      display: 'flex',
      flexDirection: 'column',
      height: '100dvh',
      background: 'var(--color-bg)',
      overflow: 'hidden',
    }}>
      {/* ─── Demo Mode Banner ──────────────────────────────────────── */}
      {isDemoMode && (
        <div style={{
          background: '#18181b',
          borderBottom: '1px solid #27272a',
          padding: '8px 20px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          fontSize: 12,
          color: '#e4e4e7',
          flexShrink: 0,
          zIndex: 20,
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <span style={{
              background: '#8b5cf6',
              color: '#ffffff',
              fontSize: 10,
              fontWeight: 700,
              padding: '2px 7px',
              borderRadius: 4,
              letterSpacing: '0.06em',
              textTransform: 'uppercase',
            }}>
              ⚡ Demo Trace Active
            </span>
            <span style={{ color: '#a1a1aa' }}>
              Previewing 5-cycle autonomous research trace for <strong>Ada Vance</strong> (AI Systems Security). Zero backend wait.
            </span>
          </div>
          {onExitDemo && (
            <button
              id="exit-demo-btn"
              onClick={onExitDemo}
              style={{
                background: 'rgba(255, 255, 255, 0.08)',
                color: '#ffffff',
                border: '1px solid rgba(255, 255, 255, 0.2)',
                borderRadius: 6,
                padding: '4px 12px',
                fontSize: 11,
                fontWeight: 600,
                cursor: 'pointer',
                fontFamily: 'inherit',
                whiteSpace: 'nowrap',
                transition: 'all 0.15s ease',
              }}
              onMouseEnter={e => {
                (e.currentTarget as HTMLButtonElement).style.background = 'rgba(255, 255, 255, 0.16)';
              }}
              onMouseLeave={e => {
                (e.currentTarget as HTMLButtonElement).style.background = 'rgba(255, 255, 255, 0.08)';
              }}
            >
              Switch to Live Agent Runtime →
            </button>
          )}
        </div>
      )}

      {/* ─── Top Header ─────────────────────────────────────────────── */}
      <header style={{
        flexShrink: 0,
        display: 'flex',
        alignItems: 'center',
        padding: '0 20px',
        height: 52,
        borderBottom: '1px solid var(--color-border)',
        background: 'var(--color-bg)',
        position: 'relative',
        zIndex: 10,
      }}>
        {/* Wordmark */}
        <span style={{
          fontSize: 13,
          fontWeight: 700,
          letterSpacing: '-0.02em',
          color: 'var(--color-text)',
          marginRight: 'auto',
        }}>
          THREAD
        </span>

        {/* Status */}
        <StatusBadge state={runtimeState} dbStatus={dbStatus} />

        {/* Agent menu */}
        <div style={{ position: 'relative', marginLeft: 20 }}>
          <button
            id="agent-menu-btn"
            onClick={() => setShowMenu(!showMenu)}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              padding: '5px 10px',
              background: 'var(--color-bg-subtle)',
              border: '1px solid var(--color-border)',
              borderRadius: 7,
              cursor: 'pointer',
              fontSize: 12,
              color: 'var(--color-text)',
              fontFamily: 'inherit',
              fontWeight: 500,
              letterSpacing: '-0.01em',
              maxWidth: 160,
            }}
          >
            <span style={{
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}>
              {personaName || agentId.slice(0, 8)}
            </span>
            <svg width="10" height="10" viewBox="0 0 10 10" fill="none" style={{
              transform: showMenu ? 'rotate(180deg)' : 'none',
              transition: 'transform 0.15s',
              flexShrink: 0,
              opacity: 0.5,
            }}>
              <path d="M2 3.5L5 6.5L8 3.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
            </svg>
          </button>

          {showMenu && (
            <div
              style={{
                position: 'absolute',
                top: 'calc(100% + 6px)',
                right: 0,
                background: 'var(--color-bg)',
                border: '1px solid var(--color-border)',
                borderRadius: 9,
                boxShadow: '0 4px 16px rgba(0,0,0,0.08)',
                minWidth: 160,
                overflow: 'hidden',
                animationName: 'fade-up',
                animationDuration: '0.15s',
                animationTimingFunction: 'ease',
                animationFillMode: 'both',
                zIndex: 100,
              }}
            >
              {/* Agent info */}
              <div style={{
                padding: '12px 14px',
                borderBottom: '1px solid var(--color-border)',
              }}>
                <p style={{ fontSize: 12, fontWeight: 600, color: 'var(--color-text)', marginBottom: 2 }}>
                  {personaName}
                </p>
                <p style={{ fontSize: 11, color: 'var(--color-text-tertiary)' }}>
                  {personaDomain}
                </p>
                {workspace?.runtime_config && (
                  <p style={{ fontSize: 10, color: 'var(--color-text-secondary)', marginTop: 4 }}>
                    {workspace.runtime_config.llm_provider} · {(workspace.runtime_config.llm_model || '').split('/').pop()} · img:{workspace.runtime_config.image_mode}
                  </p>
                )}
              </div>

              {/* Controls */}
              {isActive ? (
                <MenuButton
                  id="pause-agent-btn"
                  label={isStopping ? 'Stopping…' : 'Pause Agent'}
                  icon={<PauseIcon />}
                  onClick={() => { setShowMenu(false); onStop(); }}
                  disabled={isStopping}
                />
              ) : (
                <MenuButton
                  id="resume-agent-btn"
                  label={isStarting ? 'Starting…' : 'Resume Agent'}
                  icon={<PlayIcon />}
                  onClick={() => { setShowMenu(false); onStart(); }}
                  disabled={isStarting}
                />
              )}

              {!isDemoMode && (
                <MenuButton
                  id="configure-agent-btn"
                  label="Model & Image Settings"
                  icon={<SettingsIcon />}
                  onClick={openSettingsModal}
                />
              )}

              {/* Switch between other created agents */}
              {!isDemoMode && onSelectAgent && agentsList.filter(a => a.id !== agentId).length > 0 && (
                <div style={{ borderTop: '1px solid var(--color-border)', padding: '6px 0' }}>
                  <p style={{ padding: '4px 14px', fontSize: 10, fontWeight: 600, color: 'var(--color-text-tertiary)', textTransform: 'uppercase' }}>
                    Switch Agent
                  </p>
                  {agentsList.filter(a => a.id !== agentId).slice(0, 4).map(a => (
                    <MenuButton
                      key={a.id}
                      id={`switch-agent-${a.id}`}
                      label={`${a.persona.name} (${a.llm_provider || 'default'})`}
                      icon={<DotMini />}
                      onClick={() => { setShowMenu(false); onSelectAgent(a.id); }}
                    />
                  ))}
                </div>
              )}

              {/* Separator + reset */}
              <div style={{ borderTop: '1px solid var(--color-border)', padding: '4px 0' }}>
                <MenuButton
                  id="new-agent-btn"
                  label="New Agent"
                  icon={<PlusIcon />}
                  onClick={() => { setShowMenu(false); onReset(); }}
                  danger
                />
              </div>
            </div>
          )}
        </div>
      </header>

      {/* ─── Runtime / Image Settings Modal ──────────────────────── */}
      {showSettings && (
        <div style={{
          position: 'fixed',
          inset: 0,
          background: 'rgba(0,0,0,0.45)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          zIndex: 200,
          padding: 16,
        }}>
          <div style={{
            width: '100%',
            maxWidth: 400,
            background: 'var(--color-bg)',
            border: '1px solid var(--color-border)',
            borderRadius: 12,
            padding: 22,
          }}>
            <h3 style={{ fontSize: 15, fontWeight: 600, color: 'var(--color-text)', marginBottom: 4 }}>
              Agent Runtime Settings
            </h3>
            <p style={{ fontSize: 12, color: 'var(--color-text-secondary)', marginBottom: 16 }}>
              Switch LLM provider, model, or conditional post illustration mode for {personaName}.
            </p>
            <form onSubmit={handleSaveConfig} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div>
                <label style={{ display: 'block', fontSize: 11, fontWeight: 600, marginBottom: 4 }}>Provider</label>
                <select
                  value={editProvider}
                  onChange={e => setEditProvider(e.target.value)}
                  style={{ width: '100%', padding: '8px 10px', borderRadius: 7, border: '1px solid var(--color-border)', background: 'var(--color-bg)', color: 'var(--color-text)', fontSize: 13 }}
                >
                  <option value="groq">Groq</option>
                  <option value="openai">OpenAI</option>
                  <option value="gemini">Google Gemini</option>
                  <option value="anthropic">Anthropic Claude</option>
                  <option value="openrouter">OpenRouter</option>
                  <option value="together">Together AI</option>
                  <option value="ollama">Ollama (Local)</option>
                  <option value="huggingface">HuggingFace</option>
                  <option value="custom">Custom URL</option>
                </select>
              </div>
              <div>
                <label style={{ display: 'block', fontSize: 11, fontWeight: 600, marginBottom: 4 }}>Model ID</label>
                <input
                  type="text"
                  value={editModel}
                  onChange={e => setEditModel(e.target.value)}
                  placeholder="Model name"
                  style={{ width: '100%', padding: '8px 10px', borderRadius: 7, border: '1px solid var(--color-border)', background: 'var(--color-bg)', color: 'var(--color-text)', fontSize: 13 }}
                />
              </div>
              <div>
                <label style={{ display: 'block', fontSize: 11, fontWeight: 600, marginBottom: 4 }}>
                  API Key Override {workspace?.runtime_config?.has_custom_api_key ? '(saved — leave blank to keep)' : '(optional)'}
                </label>
                <input
                  type="password"
                  value={editApiKey}
                  onChange={e => setEditApiKey(e.target.value)}
                  placeholder="Enter new key to override"
                  style={{ width: '100%', padding: '8px 10px', borderRadius: 7, border: '1px solid var(--color-border)', background: 'var(--color-bg)', color: 'var(--color-text)', fontSize: 13 }}
                />
              </div>
              {(editProvider === 'custom' || editProvider === 'ollama') && (
                <div>
                  <label style={{ display: 'block', fontSize: 11, fontWeight: 600, marginBottom: 4 }}>Base URL</label>
                  <input
                    type="text"
                    value={editBaseUrl}
                    onChange={e => setEditBaseUrl(e.target.value)}
                    placeholder="https://.../v1/chat/completions"
                    style={{ width: '100%', padding: '8px 10px', borderRadius: 7, border: '1px solid var(--color-border)', background: 'var(--color-bg)', color: 'var(--color-text)', fontSize: 13 }}
                  />
                </div>
              )}
              <div>
                <label style={{ display: 'block', fontSize: 11, fontWeight: 600, marginBottom: 4 }}>Post Illustrations</label>
                <select
                  value={editImageMode}
                  onChange={e => setEditImageMode(e.target.value as 'auto' | 'always' | 'off')}
                  style={{ width: '100%', padding: '8px 10px', borderRadius: 7, border: '1px solid var(--color-border)', background: 'var(--color-bg)', color: 'var(--color-text)', fontSize: 13 }}
                >
                  <option value="auto">Smart — only if post requires visual</option>
                  <option value="always">Always generate visual</option>
                  <option value="off">Off — text only</option>
                </select>
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 6 }}>
                <button
                  type="button"
                  onClick={() => setShowSettings(false)}
                  style={{ padding: '7px 14px', borderRadius: 7, border: '1px solid var(--color-border)', background: 'var(--color-bg-subtle)', color: 'var(--color-text)', fontSize: 12, fontWeight: 600, cursor: 'pointer' }}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isSavingConfig}
                  style={{ padding: '7px 14px', borderRadius: 7, border: 'none', background: 'var(--color-text)', color: '#fff', fontSize: 12, fontWeight: 600, cursor: 'pointer' }}
                >
                  {isSavingConfig ? 'Saving…' : 'Save Changes'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ─── Content ─────────────────────────────────────────────────── */}
      <div style={{ flex: 1, display: 'flex', overflow: 'hidden' }}>

        {/* Desktop sidebar */}
        <nav style={{
          width: 220,
          flexShrink: 0,
          borderRight: '1px solid var(--color-border)',
          padding: '20px 14px',
          display: 'flex',
          flexDirection: 'column',
          gap: 4,
          overflowY: 'auto',
        }}
          className="sidebar"
        >
          <NavItem
            id="nav-feed"
            label="Feed"
            count={feed?.posts?.length}
            active={tab === 'feed'}
            onClick={() => setTab('feed')}
          />
          <NavItem
            id="nav-workspace"
            label="Workspace"
            active={tab === 'workspace'}
            onClick={() => setTab('workspace')}
          />

          {/* Stats strip */}
          {status && (
            <div style={{
              marginTop: 'auto',
              paddingTop: 20,
              borderTop: '1px solid var(--color-border)',
              display: 'flex',
              flexDirection: 'column',
              gap: 8,
            }}>
              <StatRow label="Posts"    value={status.posts_count} />
              <StatRow label="Beliefs"  value={status.beliefs_count} />
              <StatRow label="Cycles"   value={status.cycles_count} />
            </div>
          )}
        </nav>

        {/* Main content */}
        <main style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column' }}>
          {tab === 'feed' ? (
            <FeedPanel
              feed={feed}
              domain={personaDomain}
              error={error}
              isActive={isActive}
              isDemoMode={isDemoMode}
            />
          ) : (
            <div style={{ padding: '0 32px', maxWidth: 760, width: '100%', margin: '0 auto' }}>
              {/* Persona header in workspace tab */}
              <div style={{
                paddingTop: 28,
                paddingBottom: 24,
                borderBottom: '1px solid var(--color-border)',
                marginBottom: 0,
              }}>
                <p style={{
                  fontSize: 11,
                  fontWeight: 600,
                  letterSpacing: '0.07em',
                  textTransform: 'uppercase',
                  color: 'var(--color-text-tertiary)',
                  marginBottom: 6,
                }}>
                  Agent
                </p>
                <h1 style={{
                  fontSize: 22,
                  fontWeight: 600,
                  color: 'var(--color-text)',
                  letterSpacing: '-0.03em',
                  marginBottom: 4,
                }}>
                  {personaName}
                </h1>
                <p style={{ fontSize: 14, color: 'var(--color-text-secondary)' }}>
                  {personaDomain}
                </p>
              </div>
              <WorkspacePanel workspace={workspace} isDemoMode={isDemoMode} />
            </div>
          )}
        </main>
      </div>

      {/* ─── Mobile bottom tab bar ───────────────────────────────────── */}
      <nav style={{
        display: 'none',
        borderTop: '1px solid var(--color-border)',
        background: 'var(--color-bg)',
        padding: '8px 24px',
        gap: 0,
        flexShrink: 0,
      }}
        className="mobile-tabs"
      >
        <MobileTab label="Feed" active={tab === 'feed'} onClick={() => setTab('feed')} />
        <MobileTab label="Workspace" active={tab === 'workspace'} onClick={() => setTab('workspace')} />
      </nav>

      {/* Click-outside to close menu */}
      {showMenu && (
        <div
          style={{ position: 'fixed', inset: 0, zIndex: 9 }}
          onClick={() => setShowMenu(false)}
        />
      )}

      <style>{`
        @media (max-width: 640px) {
          .sidebar { display: none !important; }
          .mobile-tabs { display: flex !important; }
        }
      `}</style>
    </div>
  );
}

/* ─── Sub-components ─────────────────────────────────────────────────── */

function NavItem({
  id, label, count, active, onClick
}: { id: string; label: string; count?: number; active: boolean; onClick: () => void }) {
  return (
    <button
      id={id}
      onClick={onClick}
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        width: '100%',
        padding: '7px 10px',
        background: active ? 'var(--color-bg-muted)' : 'none',
        border: 'none',
        borderRadius: 7,
        cursor: 'pointer',
        fontSize: 13,
        fontWeight: active ? 600 : 400,
        color: active ? 'var(--color-text)' : 'var(--color-text-secondary)',
        fontFamily: 'inherit',
        letterSpacing: '-0.01em',
        textAlign: 'left',
        transition: 'background 0.1s',
      }}
      onMouseEnter={e => { if (!active) (e.currentTarget as HTMLButtonElement).style.background = 'var(--color-bg-subtle)'; }}
      onMouseLeave={e => { if (!active) (e.currentTarget as HTMLButtonElement).style.background = 'none'; }}
    >
      {label}
      {count !== undefined && count > 0 && (
        <span style={{
          fontSize: 11,
          fontWeight: 500,
          color: 'var(--color-text-tertiary)',
          background: 'var(--color-bg-muted)',
          borderRadius: 10,
          padding: '1px 6px',
        }}>
          {count}
        </span>
      )}
    </button>
  );
}

function StatRow({ label, value }: { label: string; value: number }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
      <span style={{ fontSize: 12, color: 'var(--color-text-tertiary)' }}>{label}</span>
      <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--color-text-secondary)', fontVariantNumeric: 'tabular-nums' }}>
        {value}
      </span>
    </div>
  );
}

function MenuButton({
  id, label, icon, onClick, disabled, danger,
}: { id: string; label: string; icon: React.ReactNode; onClick: () => void; disabled?: boolean; danger?: boolean }) {
  return (
    <button
      id={id}
      onClick={onClick}
      disabled={disabled}
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: 8,
        width: '100%',
        padding: '9px 14px',
        background: 'none',
        border: 'none',
        cursor: disabled ? 'not-allowed' : 'pointer',
        fontSize: 13,
        color: danger ? 'var(--color-error)' : 'var(--color-text)',
        fontFamily: 'inherit',
        opacity: disabled ? 0.5 : 1,
        textAlign: 'left',
        letterSpacing: '-0.01em',
        transition: 'background 0.1s',
      }}
      onMouseEnter={e => { if (!disabled) (e.currentTarget as HTMLButtonElement).style.background = 'var(--color-bg-subtle)'; }}
      onMouseLeave={e => { (e.currentTarget as HTMLButtonElement).style.background = 'none'; }}
    >
      {icon}
      {label}
    </button>
  );
}

function MobileTab({ label, active, onClick }: { label: string; active: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      style={{
        flex: 1,
        padding: '8px 0',
        background: 'none',
        border: 'none',
        cursor: 'pointer',
        fontSize: 13,
        fontWeight: active ? 600 : 400,
        color: active ? 'var(--color-text)' : 'var(--color-text-secondary)',
        fontFamily: 'inherit',
        letterSpacing: '-0.01em',
      }}
    >
      {label}
    </button>
  );
}

import React from 'react';

function PlayIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <path d="M3 2.5L9.5 6L3 9.5V2.5Z" fill="currentColor" />
    </svg>
  );
}

function PauseIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <rect x="2.5" y="2" width="3" height="8" rx="1" fill="currentColor"/>
      <rect x="6.5" y="2" width="3" height="8" rx="1" fill="currentColor"/>
    </svg>
  );
}

function PlusIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <path d="M6 2V10M2 6H10" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/>
    </svg>
  );
}

function SettingsIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <circle cx="6" cy="6" r="2" stroke="currentColor" strokeWidth="1.3"/>
      <path d="M6 1.5V2.8M6 9.2V10.5M1.5 6H2.8M9.2 6H10.5" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round"/>
    </svg>
  );
}

function DotMini() {
  return (
    <span style={{ width: 6, height: 6, borderRadius: '50%', background: 'var(--color-text-tertiary)', display: 'inline-block' }} />
  );
}
