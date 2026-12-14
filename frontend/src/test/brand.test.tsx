// rebrand-skai-knowledge-graph-agent: the public icon and the in-app mark draw the same graph.
import { describe, expect, it } from 'vitest'
import svg from '../../public/brand/app-mark.svg?raw'
import { APP_MARK } from '../brand/AppLogo'

const doc = new DOMParser().parseFromString(svg, 'image/svg+xml')
const num = (el: Element, a: string) => Number(el.getAttribute(a))

describe('SKAI Knowledge Graph Agent mark', () => {
  it('public/brand/app-mark.svg matches APP_MARK', () => {
    expect(doc.documentElement.getAttribute('viewBox')).toBe(`0 0 ${APP_MARK.size} ${APP_MARK.size}`)
    expect(num(doc.querySelector('rect')!, 'rx')).toBe(APP_MARK.radius)
    expect([...doc.querySelectorAll('stop')].map((s) => s.getAttribute('stop-color'))).toEqual([...APP_MARK.gradient])

    const h = doc.querySelector('ellipse')!
    expect({ cx: num(h, 'cx'), cy: num(h, 'cy'), rx: num(h, 'rx'), ry: num(h, 'ry'), opacity: num(h, 'opacity') })
      .toEqual(APP_MARK.highlight)

    const circles = [...doc.querySelectorAll('circle')].map((c) => ({
      cx: num(c, 'cx'), cy: num(c, 'cy'), r: num(c, 'r'), fill: c.getAttribute('fill'),
      ...(c.getAttribute('stroke') ? { ring: c.getAttribute('stroke') } : {}),
    }))
    expect(circles).toEqual(APP_MARK.nodes)
    for (const c of doc.querySelectorAll('circle[stroke]')) expect(num(c, 'stroke-width')).toBe(APP_MARK.ringWidth)

    const lines = [...doc.querySelectorAll('line')].map((l) => [
      num(l, 'x1'), num(l, 'y1'), num(l, 'x2'), num(l, 'y2'), num(l, 'stroke-width'),
    ])
    const { nodes } = APP_MARK
    expect(lines).toEqual(APP_MARK.edges.map((e) => [nodes[e.a].cx, nodes[e.a].cy, nodes[e.b].cx, nodes[e.b].cy, e.width]))
  })
})
