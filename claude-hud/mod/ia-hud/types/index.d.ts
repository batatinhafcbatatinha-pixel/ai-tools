export type Limit = { kind: string; percentUsed: number; resetsAt?: string }
export type AiStatus = 'ok' | 'erro' | 'checando'
export type Ais = Record<string, AiStatus>

declare module 'claude-code' {
  interface PluginState {
    'ia-hud': { limits: Shaped<Limit[]>; ais: Shaped<Ais> }
  }
}
