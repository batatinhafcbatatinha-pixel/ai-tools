import { expect, test } from 'claude-code/testing'

const BAND = {
  plugin: 'ia-hud',
  component: 'AbovePrompt',
  props: { hasSurvey: false, bodyColumns: 100 },
} as const

test('o painel mostra as barras de uso e as IAs', async ($, on) => {
  on('session.measure', (_, e) => ({ changed: e.changed }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: '1.0', stderr: '' } }))

  await $.session.measure({
    context: { contextWindowSize: 200000 } as never,
    rateLimits: [
      { kind: 'five_hour', percentUsed: 10 },
      { kind: 'seven_day', percentUsed: 2 },
    ],
    changed: ['rateLimits'],
  })

  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface } as never)
    expect(await ui.find({ type: 'Text', text: /Tokens/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /10%/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /Semana/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /gemini/ })).toBeDefined()
    await ui.unmount()
  }
})
