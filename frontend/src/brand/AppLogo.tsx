import { useId } from 'react'

/**
 * The SKAI Knowledge Graph Agent mark, drawn after the SKAI Research Group logo's "A with a graph":
 * a rounded tile in the SKAI gradient, a white "A" made of graph edges between three nodes, and a
 * yellow agent node at its centre linked to the three corners (the yellow of the SKAI swoosh).
 * public/brand/app-mark.svg draws the same geometry; a unit test keeps the two in step.
 */
export const APP_MARK = {
  size: 64,
  radius: 15,
  gradient: ['#10508f', '#1f80bd', '#43b5e2'] as const,
  highlight: { cx: 20, cy: 6, rx: 34, ry: 16, opacity: 0.16 },
  nodes: [
    { cx: 32, cy: 13, r: 5.5, fill: '#ffffff' }, // apex
    { cx: 15, cy: 50, r: 5.5, fill: '#ffffff' }, // left foot
    { cx: 49, cy: 50, r: 5.5, fill: '#ffffff' }, // right foot
    { cx: 32, cy: 37, r: 7, fill: '#f5b82e', ring: '#ffffff' }, // the agent
  ],
  edges: [
    { a: 0, b: 1, width: 5.5 },
    { a: 0, b: 2, width: 5.5 },
    { a: 3, b: 0, width: 3 },
    { a: 3, b: 1, width: 3 },
    { a: 3, b: 2, width: 3 },
  ],
  ringWidth: 2.5,
}

export function AppMark({ size = 32, className }: { size?: number; className?: string }) {
  const uid = useId().replace(/:/g, '')
  const grad = `app-g-${uid}`
  const clip = `app-c-${uid}`
  const { nodes, edges, gradient, highlight: h } = APP_MARK
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox={`0 0 ${APP_MARK.size} ${APP_MARK.size}`}
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <linearGradient id={grad} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor={gradient[0]} />
          <stop offset="0.55" stopColor={gradient[1]} />
          <stop offset="1" stopColor={gradient[2]} />
        </linearGradient>
        <clipPath id={clip}>
          <rect width={APP_MARK.size} height={APP_MARK.size} rx={APP_MARK.radius} />
        </clipPath>
      </defs>
      <rect width={APP_MARK.size} height={APP_MARK.size} rx={APP_MARK.radius} fill={`url(#${grad})`} />
      <ellipse cx={h.cx} cy={h.cy} rx={h.rx} ry={h.ry} fill="#ffffff" opacity={h.opacity} clipPath={`url(#${clip})`} />
      <g stroke="#ffffff" strokeLinecap="round">
        {edges.map((e) => (
          <line
            key={`${e.a}-${e.b}`}
            x1={nodes[e.a].cx}
            y1={nodes[e.a].cy}
            x2={nodes[e.b].cx}
            y2={nodes[e.b].cy}
            strokeWidth={e.width}
          />
        ))}
      </g>
      {nodes.map((n, i) => (
        <circle
          key={i}
          cx={n.cx}
          cy={n.cy}
          r={n.r}
          fill={n.fill}
          stroke={n.ring}
          strokeWidth={n.ring ? APP_MARK.ringWidth : undefined}
        />
      ))}
    </svg>
  )
}

/** Mark plus the product name as text: a gradient "SKAI" wordmark and "Knowledge Graph Agent". */
export function AppLogo({ layout = 'inline' }: { layout?: 'inline' | 'stacked' }) {
  return (
    <span className={`app-logo app-logo-${layout}`}>
      <AppMark size={layout === 'stacked' ? 72 : 36} className="app-mark" />
      <span className="app-name">
        <span className="app-word">SKAI</span> <span className="app-subtitle">Knowledge Graph Agent</span>
      </span>
    </span>
  )
}

/** Credit line for the stand-alone account pages (sign-in, forced password change). */
export function SkaiCredit() {
  return (
    <p className="auth-footer small muted">
      <a href="https://skai.etsisi.upm.es/" target="_blank" rel="noopener noreferrer">
        SKAI Research Group
      </a>{' '}
      · ETSI Sistemas Informáticos · Universidad Politécnica de Madrid
    </p>
  )
}
