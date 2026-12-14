// Full admin and user journey against the compose stack with scripted agent runs (task 9.1).
import { expect, test, type Browser, type Page } from '@playwright/test'

test.describe.configure({ mode: 'serial' })

const ADMIN = { email: 'admin@e2e.test', first: 'e2e-bootstrap-password', password: 'e2e-admin-password-1' }
const USER1 = { email: 'ana@e2e.test', first: 'ana-first-password', password: 'ana-own-password-1' }
const USER2 = { email: 'bo@e2e.test', first: 'bo-first-password', password: 'bo-own-password-12' }
const GRAPHDB = { url: 'http://graphdb:7200', user: 'reader', password: 'reader-dev-password' }

let admin: Page
let user1: Page
let user1ConversationUrl = ''

async function signIn(page: Page, email: string, password: string) {
  await page.goto('/login')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

async function changePassword(page: Page, current: string, next: string) {
  await expect(page.getByText('You must choose a new password before using the platform.')).toBeVisible()
  await page.getByLabel('Current password').fill(current)
  await page.getByLabel(/^New password/).fill(next)
  await page.getByLabel('Repeat the new password').fill(next)
  await page.getByRole('button', { name: 'Change password' }).click()
  await expect(page.getByRole('navigation', { name: 'Main' })).toBeVisible()
}

async function newPage(browser: Browser) {
  return (await browser.newContext()).newPage()
}

test('admin: bootstrap sign-in and forced password change', async ({ browser }) => {
  admin = await newPage(browser)
  await signIn(admin, ADMIN.email, ADMIN.first)
  await changePassword(admin, ADMIN.first, ADMIN.password)
  await expect(admin.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Users' })).toBeVisible()
})

test('admin: connects the subscription token (validation stubbed)', async () => {
  await admin.goto('/admin/license')
  await expect(admin.getByText('Not connected')).toBeVisible()
  await expect(admin.getByTestId('personal-use-notice')).toContainText('Personal use only')
  // A Console API key is refused before any validation.
  const consoleKey = 'sk-ant-api03-' + 'q'.repeat(60)
  await admin.getByLabel('Subscription token', { exact: true }).fill(consoleKey)
  await admin.getByRole('button', { name: 'Validate and save' }).click()
  await expect(admin.getByRole('alert')).toContainText('claude setup-token')
  await expect(admin.getByText('Not connected')).toBeVisible()
  // The token printed by `claude setup-token` is accepted, then only shown masked.
  const token = 'sk-ant-oat01-e2e-' + 'x'.repeat(40) + 'WXYZ'
  await admin.getByLabel('Subscription token', { exact: true }).fill(token)
  await admin.getByRole('button', { name: 'Validate and save' }).click()
  await expect(admin.getByText('Connected', { exact: true })).toBeVisible()
  await expect(admin.getByTestId('masked-token')).toHaveText('…WXYZ')
  expect(await admin.content()).not.toContain(token)
})

test('admin: configures the endpoint and describes two repositories', async () => {
  await admin.goto('/admin/knowledge-graph')
  await admin.getByLabel('Base URL').fill(GRAPHDB.url)
  await admin.getByLabel('Username').fill(GRAPHDB.user)
  await admin.getByLabel('Password').fill(GRAPHDB.password)
  await admin.getByRole('button', { name: 'Test and save' }).click()
  await expect(admin.getByText(/The account is read-only/)).toBeVisible()
  for (const id of ['projects', 'people']) await expect(admin.getByLabel(`Available to the assistant: ${id}`)).toBeChecked()
  await expect(admin.locator('[data-testid^="repo-"]')).toHaveCount(2)

  const describe = async (id: string, name: string, description: string) => {
    const row = admin.getByTestId(`repo-${id}`)
    await row.getByLabel(`Display name of ${id}`).fill(name)
    await row.getByLabel(`Description of ${id}`).fill(description)
    await row.getByRole('button', { name: 'Save' }).click()
    await expect(row.getByRole('button', { name: 'Save' })).toBeDisabled()
  }
  await describe('projects', 'Research projects', 'Projects with funders and members.')
  await describe('people', 'People', 'People with job titles and employers.')
})

test('admin: refuses write-capable GraphDB credentials', async () => {
  await admin.goto('/admin/knowledge-graph')
  await admin.getByLabel('Username').fill('writer')
  await admin.getByLabel('Password').fill('writer-dev-password')
  await admin.getByRole('button', { name: 'Test and save' }).click()
  await expect(admin.getByRole('alert')).toContainText(/write/i)
  // The stored read-only configuration is unchanged.
  await admin.reload()
  await expect(admin.getByLabel('Username')).toHaveValue('reader')
})

test('admin: creates two users', async () => {
  await admin.goto('/admin/users')
  for (const u of [USER1, USER2]) {
    const form = admin.getByRole('form', { name: 'Create user' })
    await form.getByLabel('Email').fill(u.email)
    await form.getByLabel('Name').fill(u.email.split('@')[0])
    await form.getByLabel('Initial password').fill(u.first)
    await form.getByRole('button', { name: 'Create' }).click()
    await expect(admin.getByRole('cell', { name: u.email })).toBeVisible()
  }
})

test('user: changes password, chats, sees streamed text and labelled query cards', async ({ browser }) => {
  user1 = await newPage(browser)
  await signIn(user1, USER1.email, USER1.first)
  await changePassword(user1, USER1.first, USER1.password)
  await expect(user1.getByRole('navigation', { name: 'Main' })).not.toContainText('Users')

  const panel = user1.getByRole('region', { name: 'Available knowledge graphs' })
  await expect(panel).toContainText('Research projects')
  await expect(panel).toContainText('People')

  await user1.getByLabel('Message').fill('Which projects exist and who works on them?')
  await user1.getByRole('button', { name: 'Send' }).click()
  await expect(user1).toHaveURL(/\/c\//)
  user1ConversationUrl = new URL(user1.url()).pathname

  const answer = user1.getByTestId('msg-assistant').last()
  await expect(answer).toContainText('Stub answer.')
  await expect(answer.locator('strong')).toHaveText('Stub answer.')
  await expect(answer).toContainText('Repositories offered: people, projects.')
  const cards = answer.getByTestId('tool-card')
  await expect(cards).toHaveCount(2)
  await expect(cards.locator('.repo-chip')).toHaveText(['people', 'projects'])
  await cards.first().locator('summary').click()
  await expect(cards.first().getByLabel('SPARQL query')).toContainText('SELECT ?s')
  await expect(cards.first().getByRole('table')).toContainText('https://example.org/people/0')
  await expect(user1.getByLabel('Message')).toBeEnabled()
})

test('user: the workspace carries the SKAI Knowledge Graph Agent identity and credits SKAI in the footer', async () => {
  await user1.goto(user1ConversationUrl)
  await expect(user1).toHaveTitle('SKAI Knowledge Graph Agent')
  const home = user1.getByRole('link', { name: 'SKAI Knowledge Graph Agent, home' })
  await expect(home).toBeVisible()
  await expect(user1.locator('header').getByRole('img', { name: 'SKAI Research Group' })).toHaveCount(0)

  const footer = user1.getByRole('contentinfo')
  const credit = footer.getByRole('link', { name: /SKAI Research Group/ })
  await expect(credit).toBeVisible()
  await expect(credit).toHaveAttribute('href', 'https://skai.etsisi.upm.es/')
  await expect(footer.getByRole('img', { name: 'SKAI Research Group' })).toBeVisible()

  // The footer sits below the message box, and both are on screen.
  const box = (await user1.getByLabel('Message').boundingBox())!
  const foot = (await footer.boundingBox())!
  const viewport = user1.viewportSize()!
  expect(foot.y).toBeGreaterThanOrEqual(box.y + box.height)
  expect(foot.y + foot.height).toBeLessThanOrEqual(viewport.height + 1)

  await home.click()
  await expect(user1).toHaveURL(/\/$/)
})

test('user: stops a second answer', async () => {
  await user1.getByLabel('Message').fill('Give me a slow and long answer')
  await user1.getByRole('button', { name: 'Send' }).click()
  const answer = user1.getByTestId('msg-assistant').last()
  await expect(answer).toContainText('word3')
  await expect(user1.getByLabel('Message')).toBeDisabled()
  await user1.getByRole('button', { name: 'Stop' }).click()
  await expect(answer.getByRole('status')).toHaveText('Stopped.')
  await expect(user1.getByLabel('Message')).toBeEnabled()
  const stoppedText = await answer.innerText()
  await user1.waitForTimeout(500)
  expect(await answer.innerText()).toBe(stoppedText) // nothing more arrives
  // The history after a reload keeps the partial answer marked as stopped.
  await user1.reload()
  await expect(user1.getByTestId('msg-assistant').last()).toContainText('word3')
  await expect(user1.getByTestId('msg-assistant').last().getByRole('status')).toHaveText('Stopped.')
})

test('user: asks for a file and gets a public, temporary download link', async ({ browser, request }) => {
  await user1.goto('/')
  await user1.getByLabel('Message').fill('Please export the projects as CSV')
  await user1.getByRole('button', { name: 'Send' }).click()
  const answer = user1.getByTestId('msg-assistant').last()
  const link = answer.getByRole('link', { name: 'projects.csv' })
  await expect(link).toBeVisible()
  await expect(answer).toContainText('expires in 48 hours')
  await expect(link).toHaveAttribute('target', '_blank')
  const href = (await link.getAttribute('href')) ?? ''
  expect(href).toMatch(/^http:\/\/localhost:\d+\/files\/[A-Za-z0-9_-]{43,}\/projects\.csv$/)

  // No session at all: a fresh API context with no cookies can download it.
  const r = await request.get(href, { headers: { Cookie: '' } })
  expect(r.status()).toBe(200)
  expect(r.headers()['content-disposition']).toContain('attachment; filename="projects.csv"')
  expect(r.headers()['x-content-type-options']).toBe('nosniff')
  expect(await r.text()).toBe('project,title\nP1,Alpha\nP2,Beta\n')

  // A browser that is not signed in downloads it as a file.
  const anon = await browser.newContext()
  const page = await anon.newPage()
  const download = page.waitForEvent('download')
  await page.goto(href).catch(() => {}) // navigation is aborted by the download
  expect((await download).suggestedFilename()).toBe('projects.csv')
  await anon.close()

  // A guessed link reveals nothing.
  const guessed = href.replace(/files\/[^/]+\//, 'files/' + 'A'.repeat(43) + '/')
  expect((await request.get(guessed)).status()).toBe(404)
})

test('user: hides and shows the side panels, and the choice survives a reload', async () => {
  await user1.goto(user1ConversationUrl)
  const chats = user1.getByRole('complementary', { name: 'Conversations' })
  const graphs = user1.getByRole('region', { name: 'Available knowledge graphs' })
  const thread = user1.locator('.chat-main')
  await expect(chats).toBeVisible()
  await expect(graphs).toBeVisible()
  const narrow = (await thread.boundingBox())!.width

  await user1.getByRole('button', { name: 'Hide chat list' }).click()
  await user1.getByRole('button', { name: 'Hide knowledge graphs' }).click()
  await expect(chats).toHaveCount(0)
  await expect(graphs).toHaveCount(0)
  expect((await thread.boundingBox())!.width).toBeGreaterThan(narrow + 400) // the thread takes the freed space

  await user1.reload()
  await expect(user1.getByRole('button', { name: 'Show chat list' })).toBeVisible()
  await expect(chats).toHaveCount(0)
  await expect(graphs).toHaveCount(0)

  await user1.getByRole('button', { name: 'Show chat list' }).click()
  await user1.getByRole('button', { name: 'Show knowledge graphs' }).click()
  await expect(chats).toBeVisible()
  await expect(graphs).toBeVisible()

  // Narrow screens: no side panels and no toggles.
  const size = user1.viewportSize()!
  await user1.setViewportSize({ width: 800, height: size.height })
  await expect(chats).toBeHidden()
  await expect(graphs).toBeHidden()
  await expect(user1.getByRole('button', { name: 'Hide chat list' })).toBeHidden()
  await user1.setViewportSize(size)
})

test('admin: explicitly accepts a write-capable GraphDB account', async () => {
  await admin.goto('/admin/knowledge-graph')
  await admin.getByLabel('Username').fill('writer')
  await admin.getByLabel('Password').fill('writer-dev-password')
  await admin.getByRole('button', { name: 'Test and save' }).click()
  const panel = admin.getByTestId('accept-write-access')
  await expect(panel).toBeVisible()
  await expect(panel.getByRole('button', { name: 'Accept and save' })).toBeDisabled()
  await panel.getByRole('checkbox').check()
  await panel.getByRole('button', { name: 'Accept and save' }).click()
  await expect(admin.getByTestId('write-access-warning')).toContainText('This account can write')
  await admin.reload()
  await expect(admin.getByTestId('write-accepted-banner')).toBeVisible()
  await expect(admin.getByLabel('Available to the assistant: projects')).toBeChecked()
})

test('user: a write attempt stops the answer and is listed for the admin', async () => {
  await user1.goto('/')
  await user1.getByLabel('Message').fill('Please delete every project')
  await user1.getByRole('button', { name: 'Send' }).click()
  const answer = user1.getByTestId('msg-assistant').last()
  await expect(answer.getByRole('alert')).toHaveText('The assistant can only read the knowledge graph; it cannot change it.')
  await expect(answer).toContainText('Deleting those projects.')
  await expect(answer).not.toContainText('MUST NEVER')
  await expect(user1.getByLabel('Message')).toBeEnabled()

  await admin.goto('/admin/knowledge-graph')
  const attempts = admin.getByRole('region', { name: 'Write attempts' })
  await expect(attempts).toContainText('DELETE WHERE { ?s ?p ?o }')
  await expect(attempts).toContainText(USER1.email)
})

test('admin: back to the read-only account clears the acceptance', async () => {
  await admin.goto('/admin/knowledge-graph')
  await admin.getByLabel('Username').fill(GRAPHDB.user)
  await admin.getByLabel('Password').fill(GRAPHDB.password)
  await admin.getByRole('button', { name: 'Test and save' }).click()
  await expect(admin.getByText(/The account is read-only/)).toBeVisible()
  await expect(admin.getByTestId('write-access-warning')).toHaveCount(0)
  await admin.reload()
  await expect(admin.getByTestId('write-accepted-banner')).toHaveCount(0)
})

test('admin excludes a repository: it leaves the panel and the next run', async () => {
  await admin.goto('/admin/knowledge-graph')
  await admin.getByLabel('Available to the assistant: people').click() // saved, then re-rendered from the response
  await expect(admin.getByLabel('Available to the assistant: people')).not.toBeChecked()

  await user1.goto('/')
  const panel = user1.getByRole('region', { name: 'Available knowledge graphs' })
  await expect(panel).toContainText('Research projects')
  await expect(panel).not.toContainText('People')

  await user1.getByLabel('Message').fill('Which projects exist?')
  await user1.getByRole('button', { name: 'Send' }).click()
  const answer = user1.getByTestId('msg-assistant').last()
  await expect(answer).toContainText('Repositories offered: projects.')
  await expect(answer.getByTestId('tool-card').locator('.repo-chip')).toHaveText(['projects'])
})

test("a second user cannot see the first user's conversation", async ({ browser }) => {
  const user2 = await newPage(browser)
  await signIn(user2, USER2.email, USER2.first)
  await changePassword(user2, USER2.first, USER2.password)
  await expect(user2.getByRole('complementary', { name: 'Conversations' })).toContainText('No conversations yet.')
  await user2.goto(user1ConversationUrl)
  await expect(user2).toHaveURL(/\/$/)
  await expect(user2.getByTestId('msg-user')).toHaveCount(0)
  const res = await user2.request.get(`/api${user1ConversationUrl.replace('/c/', '/conversations/')}`)
  expect(res.status()).toBe(404)
})

test("admin deactivates the user and the user's session ends", async () => {
  await admin.goto('/admin/users')
  const row = admin.getByRole('row', { name: new RegExp(USER1.email) })
  await row.getByRole('button', { name: 'Deactivate' }).click()
  await expect(row).toContainText('deactivated')

  await user1.reload()
  await expect(user1.getByRole('button', { name: 'Sign in' })).toBeVisible()
  await signIn(user1, USER1.email, USER1.password)
  await expect(user1.getByRole('alert')).toBeVisible()
  await expect(user1).toHaveURL(/\/login$/)
})
