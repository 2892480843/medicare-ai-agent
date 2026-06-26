import { afterEach, describe, expect, it, vi } from 'vitest'

// Mock axios so importing api.ts gets a fake client we can assert against.
const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('axios', () => ({
  default: {
    create: () => ({
      get,
      post,
      interceptors: { request: { use: vi.fn() }, response: { use: vi.fn() } },
    }),
  },
}))

import {
  alertsSocketUrl,
  batchExportUrl,
  getReferralChains,
  getSimilarCases,
  getToken,
  listLeads,
  reportUrl,
  runDipAudit,
  setToken,
} from './api'

afterEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  vi.clearAllMocks()
})

describe('token storage (P6/P12)', () => {
  it('remember=true persists to localStorage', () => {
    setToken('abc', true)
    expect(localStorage.getItem('el_token')).toBe('abc')
    expect(sessionStorage.getItem('el_token')).toBeNull()
    expect(getToken()).toBe('abc')
  })

  it('remember=false uses sessionStorage only', () => {
    setToken('xyz', false)
    expect(sessionStorage.getItem('el_token')).toBe('xyz')
    expect(localStorage.getItem('el_token')).toBeNull()
    expect(getToken()).toBe('xyz')
  })

  it('null clears both stores', () => {
    setToken('abc', true)
    setToken(null)
    expect(getToken()).toBeNull()
  })
})

describe('url builders', () => {
  it('alertsSocketUrl maps http→ws on current host', () => {
    // jsdom default location is http://localhost:3000
    expect(alertsSocketUrl()).toBe(`ws://${location.host}/api/v1/ws/alerts`)
  })

  it('batchExportUrl encodes batch + format', () => {
    expect(batchExportUrl('B1', 'pdf')).toBe('/api/v1/batch/B1/export?format=pdf')
    expect(batchExportUrl('B2')).toBe('/api/v1/batch/B2/export?format=csv')
  })

  it('reportUrl builds the export path', () => {
    expect(reportUrl('CASE-1', 'html')).toBe('/api/v1/reports/audit/CASE-1?format=html')
  })
})

describe('client calls (URL + response unwrapping)', () => {
  it('getSimilarCases encodes id + k and unwraps .similar', async () => {
    get.mockResolvedValue({ data: { similar: [{ case_id: 'C1', similarity: 1 }] } })
    const r = await getSimilarCases('CASE 1', 3)
    expect(get).toHaveBeenCalledWith('/dashboard/similar/CASE%201?k=3')
    expect(r[0].case_id).toBe('C1')
  })

  it('getReferralChains passes org + hops', async () => {
    get.mockResolvedValue({ data: { start: 'ORG-01', reachable: [] } })
    await getReferralChains('ORG-01', 4)
    expect(get).toHaveBeenCalledWith('/regulation/graph/referral?org=ORG-01&hops=4')
  })

  it('listLeads only adds set params and unwraps .items', async () => {
    get.mockResolvedValue({ data: { items: [{ id: 'L1' }] } })
    const r = await listLeads('dip_auditor', 50)
    const url = get.mock.calls[0][0] as string
    expect(url).toContain('module=dip_auditor')
    expect(url).toContain('min_score=50')
    expect(r[0].id).toBe('L1')
  })

  it('runDipAudit posts to the DIP endpoint', async () => {
    post.mockResolvedValue({ data: { detected: 2, high: 1, issues: [], leads: [] } })
    const r = await runDipAudit()
    expect(post).toHaveBeenCalledWith('/regulation/dip/audit')
    expect(r.detected).toBe(2)
  })
})
