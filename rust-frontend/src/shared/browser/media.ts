// CSS and pointer signals describe the surface, not the user's device.
// A short touch landscape, an external keyboard and a narrow mouse window
// have different interaction needs. Do not infer them from the user agent.
export const media = {
  workspace:
    '(max-width: 760px), (orientation: landscape) and (max-width: 1024px) and (max-height: 600px) and (pointer: coarse) and (hover: none)',
  compactScan: '(any-pointer: fine), (pointer: none), (hover: hover)',
  composer: '(max-width: 760px), (pointer: coarse)',
  terminal: '(max-width: 760px), (pointer: coarse) and (max-height: 540px)',
  directory: '(max-width: 760px)',
  reducedMotion: '(prefers-reduced-motion: reduce)',
} as const
