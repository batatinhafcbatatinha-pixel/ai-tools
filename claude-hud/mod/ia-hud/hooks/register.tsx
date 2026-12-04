import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Ais, Limit } from '../types'

const AIS = ['gemini', 'codex', 'copilot', 'claude']
const LABELS: Record<string, string> = { five_hour: '5h', seven_day: 'Semana' }

const limits = atom({ plugin: 'ia-hud', key: 'limits' } as const, [], { shape: 'limits-1' })
const ais = atom({ plugin: 'ia-hud', key: 'ais' } as const, {}, { shape: 'ais-1' })

const bar = (pct: number, width = 12) => {
  const full = Math.round((Math.min(100, Math.max(0, pct)) / 100) * width)
  return '█'.repeat(full) + '░'.repeat(width - full)
}

const barColor = (pct: number) => (pct >= 80 ? 'red' : pct >= 50 ? 'yellow' : 'green')

const resetIn = (iso?: string) => {
  if (!iso) return ''
  const ms = Date.parse(iso) - Date.now()
  if (!(ms > 0)) return ''
  const h = Math.floor(ms / 3_600_000)
  return h >= 24 ? `${Math.floor(h / 24)}d` : h > 0 ? `${h}h` : `${Math.ceil(ms / 60_000)}m`
}

// Checks each CLI with `--version`: a local process, no model tokens.
async function checkAis($: EngineInterface) {
  await update($, ais, () => Object.fromEntries(AIS.map(name => [name, 'checando' as const])))
  await Promise.all(
    AIS.map(async name => {
      let ok = false
      try {
        const r = await $.process.run(['cmd', '/c', name, '--version'], { timeoutMs: 20_000 })
        ok = r.exitCode === 0
      } catch {
        ok = false
      }
      await update($, ais, all => ({ ...all, [name]: ok ? 'ok' : 'erro' }))
    }),
  )
}

async function saveLimits($: EngineInterface, list: readonly Limit[]) {
  if (list.length === 0) return
  const kept = list.map(({ kind, percentUsed, resetsAt }) => ({ kind, percentUsed, resetsAt }))
  await update($, limits, () => kept)
  await $.store.set('limits', kept)
}

// cmd expands %USERPROFILE%: the dashboard lives in ~/.claude/dashboard.
const DASH_LAUNCHER = '%USERPROFILE%/.claude/dashboard/launch.py'

// launch.py opens claude_dash.py in a new Windows Terminal tab, unless one already runs.
async function openDashboard($: EngineInterface) {
  try {
    const r = await $.process.run(['cmd', '/c', 'python', DASH_LAUNCHER], { stdin: '', timeoutMs: 15_000 })
    $.ui.toast(
      r.exitCode === 0
        ? 'Dashboard aberto (ou já estava aberto)'
        : `Falha ao abrir o dashboard: ${(r.stderr || r.stdout).trim().slice(0, 200)}`,
    )
  } catch (err) {
    $.ui.toast(`Falha ao abrir o dashboard: ${String(err).slice(0, 200)}`)
  }
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const stored = (await $.store.get('limits')) as Limit[] | undefined
    if (stored?.length) await update($, limits, () => stored)
    void checkAis($)
    return next(e)
  })

  on('session.measure', async ($, e, next) => {
    await saveLimits($, e.rateLimits)
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)

    const { Box, Button, Text } = $.ui.resolve(e)
    const list = await read($, limits)
    const status: Ais = await read($, ais)
    const shown = list.filter(l => LABELS[l.kind])

    return (
      <Box flexDirection="row" justifyContent="flex-end" alignItems="flex-end" columnGap={1}>
        <Box key="tokens" flexDirection="column" alignItems="flex-end">
          <Box display="none" hover={{ display: 'flex' }} flexDirection="column" borderStyle="round" paddingX={1}>
            {shown.length === 0 && <Text dimColor>Sem leitura ainda</Text>}
            {shown.map(l => (
              <Box flexDirection="column">
                <Text>{LABELS[l.kind]} <Text dimColor>{resetIn(l.resetsAt) && `reinicia em ${resetIn(l.resetsAt)}`}</Text></Text>
                <Text><Text color={barColor(l.percentUsed)}>{bar(l.percentUsed)}</Text> {Math.round(l.percentUsed)}%</Text>
              </Box>
            ))}
          </Box>
          <Text dimColor hover={{ dimColor: false, bold: true }}>◂ Tokens</Text>
        </Box>
        <Box key="ais" flexDirection="column" alignItems="flex-end">
          <Box display="none" hover={{ display: 'flex' }} flexDirection="column" borderStyle="round" paddingX={1}>
            {AIS.map(name => {
              const s = status[name] ?? 'checando'
              return (
                <Text>
                  <Text color={s === 'ok' ? 'green' : s === 'erro' ? 'red' : 'yellow'}>●</Text> {name}
                </Text>
              )
            })}
            <Button key="reload" label="Recarregar" dimColor onPress={() => void checkAis($)} />
          </Box>
          <Text dimColor hover={{ dimColor: false, bold: true }}>◂ IA</Text>
        </Box>
        <Button key="dash" label="▣ Dash" plain dimColor onPress={() => void openDashboard($)} />
      </Box>
    )
  })
}
