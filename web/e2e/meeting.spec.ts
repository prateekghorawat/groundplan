import { readFile } from 'node:fs/promises'
import { type Page, expect, test } from '@playwright/test'
import { arrow, block, button, drag, newMeeting, say, side, under } from './help.ts'

test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect(error, 'error in the page').toBeUndefined())
  page.on('console', (m) => {
    if (m.type() === 'error' && !m.text().startsWith('Failed to load resource')) expect(m.text()).toBe('')
  })
})

const place = async (page: Page, id: string) => (await block(page, id).boundingBox())!

test('a whole meeting, from the first words to the build file', async ({ page }) => {
  await page.goto('/')
  await expect(block(page, 'talk')).toBeVisible()
  await page.getByRole('button', { name: /We inspect welds/ }).click()
  await button(page, 'Draw it').click()
  await expect(block(page, 'find')).toContainText('Hosted vision model')
  await expect(page.getByText('How many welds a day?')).toBeVisible()
  await expect(page.getByRole('combobox', { name: 'Meeting' })).toContainText('Weld inspection')

  await say(page, 'It has to run inside the factory')
  await expect(block(page, 'find')).toContainText('YOLO on a GPU')
  await expect(block(page, 'box')).toHaveClass(/lit/)
  await expect(block(page, 'photos')).not.toHaveClass(/lit/)

  await block(page, 'photos').click()
  await button(page, 'Amazon S3').click()
  await page.getByLabel('Your details').fill('weld-photos, eu-west-1')
  await button(page, 'Save').click()
  await expect(block(page, 'photos')).toContainText('weld-photos, eu-west-1')

  await page.getByLabel('Your question').fill('What if the photos go to S3?')
  await button(page, 'Ask').click()
  await page.getByRole('button', { name: 'Accept all 3' }).click()
  await expect(block(page, 'queue')).toBeVisible()
  await expect(page.getByRole('list').getByText('Test an old link')).toBeVisible()

  await button(page, 'For the customer').click()
  await expect(page.getByText('Fewer cracks reach your customers.')).toBeVisible()
  await expect(block(page, 'looks')).toBeVisible()
  await expect(page.getByText('This looks like a crack, 4 mm long.')).toBeVisible()
  await under(page, 'What you get').click()
  await expect(page.getByText('Half as many')).toBeVisible()

  await button(page, 'For engineers').click()
  const download = page.waitForEvent('download')
  await button(page, 'Build file').click()
  const file = await readFile(await (await download).path(), 'utf8')
  expect(file).toContain('| Weld photos | Amazon S3, private | weld-photos, eu-west-1 |')
  expect(file).toContain('Waiting line')
})

test('every tab under the drawing shows something, and lights up its parts', async ({ page }) => {
  await newMeeting(page)
  const shows = {
    'Step by step': 'A camera takes a photo of the weld.',
    Security: 'Swapped photo',
    Memory: 'Long-term: each weld',
    Evals: 'Known cracks',
    Tracing: 'Every photo',
    'If it breaks': 'A camera stops',
    Research: 'Limit what each part may do',
  }
  for (const [tab, row] of Object.entries(shows)) {
    await under(page, tab).click()
    await page.getByRole('button', { name: row }).click()
    await expect(page.locator('.react-flow__node:not(.faded) .part.lit').first()).toBeVisible()
    await expect(page.locator('.react-flow__node.faded').first()).toBeVisible()
  }
  await expect(page.getByRole('link', { name: 'owasp.org' })).toHaveAttribute('href', /^https:\/\/owasp\.org/)
  await under(page, 'What we heard').click()
  await expect(page.locator('.under b', { hasText: 'They miss cracks' })).toBeVisible()
  await expect(page.getByText('moon')).toBeHidden()
  await under(page, 'Left out').click()
  await expect(page.getByText('A chatbot')).toBeVisible()
  await under(page, 'AI cost').click()
  await expect(page.getByRole('row')).toHaveCount(3)
  await expect(page.getByText('This meeting has cost $0.10')).toBeVisible()
})

test('drag a block: it stays there after a reload, and undo puts it back', async ({ page }) => {
  await newMeeting(page)
  const other = await place(page, 'line')
  const before = await drag(page, 'evals', 20, 120)
  const after = await place(page, 'evals')
  expect(after.y - before.y).toBeGreaterThan(80)
  expect(await place(page, 'line')).toEqual(other)
  await page.reload()
  await expect(block(page, 'evals')).toBeVisible()
  await side(page, 'Your changes').click()
  await expect(button(page, 'Tidy up')).toBeEnabled()
  await button(page, 'Undo').click()
  await expect(button(page, 'Tidy up')).toBeDisabled()
})

test('drag a block onto another, and into another area', async ({ page }) => {
  await newMeeting(page)
  const target = await place(page, 'results')
  const from = await place(page, 'evals')
  await drag(page, 'evals', target.x - from.x, target.y - from.y)
  const [a, b] = [await place(page, 'evals'), await place(page, 'results')]
  const apart = a.x >= b.x + b.width || b.x >= a.x + a.width || a.y >= b.y + b.height || b.y >= a.y + a.height
  expect(apart, 'blocks do not overlap').toBe(true)
  await block(page, 'evals').click()
  await expect(page.getByLabel('Area')).toHaveValue('keep')
})

test('move a block with the keyboard', async ({ page }) => {
  await newMeeting(page)
  const before = await place(page, 'evals')
  await block(page, 'evals').focus()
  const saved = page.waitForResponse((r) => r.url().endsWith('/edits'))
  await page.keyboard.press('ArrowDown')
  await saved
  await expect.poll(async () => (await place(page, 'evals')).y).toBeGreaterThan(before.y)
  await expect(block(page, 'evals')).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('Name', { exact: true })).toHaveValue('Evals')
})

test('add a part, connect it, disconnect it, remove it', async ({ page }) => {
  await newMeeting(page)
  await side(page, 'Your changes').click()
  await button(page, 'Add a part').click()
  await page.getByLabel('Name', { exact: true }).fill('Alarm light')
  await page.getByLabel('Area').selectOption({ label: 'On the line' })
  await button(page, 'Save').click()
  const light = page.locator('.react-flow .part', { hasText: 'Alarm light' })
  await light.click()
  await page.getByLabel('Direction').selectOption('from')
  await page.getByLabel('Other part').selectOption({ label: 'Second look' })
  await page.getByLabel('What moves along it').fill('switch on')
  await button(page, 'Add arrow').click()
  const id = await light.getAttribute('data-part')
  await expect(arrow(page, 'rule', id!)).toHaveCount(1)
  await page.getByRole('button', { name: 'Remove the arrow from Second look to Alarm light' }).click()
  await expect(arrow(page, 'rule', id!)).toHaveCount(0)
  await button(page, 'Remove').first().click()
  await expect(light).toHaveCount(0)
})

test('my changes survive a redraw', async ({ page }) => {
  await newMeeting(page)
  await block(page, 'rule').click()
  await button(page, 'Remove').first().click()
  await expect(page.getByText('Nothing stops "Swapped photo" any more.')).toBeVisible()
  await say(page, 'It has to run inside the factory')
  await expect(block(page, 'box')).toBeVisible()
  await expect(block(page, 'rule')).toHaveCount(0)
  await side(page, 'Your changes').click()
  await button(page, 'Remove all my changes').click()
  await expect(block(page, 'rule')).toBeVisible()
})

test('words that are refused stay in the box, also in a new meeting', async ({ page }) => {
  await page.goto('/')
  await say(page, 'Our password: hunter2')
  await expect(page.getByRole('alert')).toContainText('password')
  await expect(page.getByLabel('What did the customer say?')).toHaveValue('Our password: hunter2')
  await say(page, 'We miss too many cracks')
  await expect(block(page, 'photos')).toBeVisible()
})

test('an open form does not undo a redraw', async ({ page }) => {
  await newMeeting(page)
  await say(page, 'Go slow, it has to run inside the factory')
  await block(page, 'find').click()
  await page.getByLabel('Your details').fill('rack 4')
  await expect(page.getByLabel('Runs on')).toHaveValue('YOLO on a GPU')
  await button(page, 'Save').click()
  await expect(block(page, 'find')).toContainText('rack 4')
  await expect(block(page, 'find')).toContainText('YOLO on a GPU')
})

test('undo in the customer picture leaves my engineering changes alone', async ({ page }) => {
  await newMeeting(page)
  await block(page, 'photos').click()
  await page.getByLabel('Your details').fill('weld-photos')
  await button(page, 'Save').click()
  await expect(block(page, 'photos')).toContainText('weld-photos')
  await button(page, 'For the customer').click()
  await expect(block(page, 'looks')).toBeVisible()
  await expect(page.getByText('Ask next')).toBeHidden()
  await block(page, 'looks').click()
  await expect(button(page, 'Undo')).toBeHidden()
  await button(page, 'Back to the whole drawing').click()
  await expect(button(page, 'Undo')).toBeDisabled()
})

test('a reload while it draws: it says so, and the drawing arrives', async ({ page }) => {
  await newMeeting(page)
  await say(page, 'Go slow, it has to run inside the factory')
  await expect(page.getByText('Drawing. This takes')).toBeVisible()
  await page.reload()
  await expect(page.getByText('Drawing. This takes')).toBeVisible()
  await expect(block(page, 'box')).toBeVisible()
  await expect(button(page, 'Draw now')).toBeHidden()
})

test('half-written text survives a look at something else', async ({ page }) => {
  await newMeeting(page)
  await side(page, 'Your changes').click()
  await page.getByLabel('Your question').fill('What if')
  await block(page, 'photos').click()
  await page.getByLabel('Your details').fill('weld-ph')
  await block(page, 'results').click()
  await expect(page.getByLabel('Your details')).toHaveValue('')
  await block(page, 'photos').click()
  await expect(page.getByLabel('Your details')).toHaveValue('weld-ph')
  await button(page, 'Back to the whole drawing').click()
  await expect(page.getByLabel('Your question')).toHaveValue('What if')
})

for (const width of [760, 390])
  test(`at ${width} px a tap on a block shows its form, with the drawing still in view`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 })
    await newMeeting(page)
    await block(page, 'api').click()
    await expect(page.getByLabel('Name', { exact: true })).toBeInViewport()
    await expect(block(page, 'api')).toBeInViewport()
    await under(page, 'Evals').click()
    await page.getByRole('button', { name: 'Known cracks' }).click()
    await expect(block(page, 'evals')).toBeInViewport()
  })

test('words for one customer never reach another one', async ({ page }) => {
  await newMeeting(page)
  const said = page.getByLabel('What did the customer say?')
  await said.fill('Only for the first customer')
  await page.getByRole('link', { name: 'Groundplan' }).click()
  await expect(said).toHaveValue('')
  await said.fill('password=hunter2')
  await button(page, 'Draw it').click()
  await expect(page.getByRole('alert')).toContainText('password')
  await expect(page).not.toHaveURL(/#\/\w/)
  await said.fill('The second customer')
  await button(page, 'Draw it').click()
  await expect(block(page, 'photos')).toBeVisible()
  await expect(page.locator('.turn')).toHaveText(['CustomerThe second customerThey miss cracks'])
  await expect(said).toHaveValue('')
  await page.goBack()
  await page.goBack()
  await expect(said).toHaveValue('Only for the first customer')
})

test('my notes are hidden while the customer picture is being written', async ({ page }) => {
  await newMeeting(page)
  await say(page, 'Please write slowly')
  await button(page, 'For the customer').click()
  await expect(page.locator('.talk')).toBeHidden({ timeout: 1000 })
  await page.keyboard.press('Escape')
  await expect(page.locator('.talk')).toBeHidden()
})

test('it listens, but only after everyone agreed', async ({ page }) => {
  const sockets: string[] = []
  page.on('websocket', (s) => sockets.push(s.url()))
  await page.goto('/')
  await button(page, 'Listen').click()
  await button(page, 'Not yet').click()
  expect(sockets).toEqual([])
  await page.getByRole('textbox').fill('half a note')
  await button(page, 'Listen').click()
  await button(page, 'Everyone agreed, start').click()
  await expect(button(page, 'Stop listening')).toBeVisible()
  await expect(page.getByRole('textbox')).toHaveValue('half a note')
  await expect(page.locator('.turn.live')).toContainText('We miss')
  await expect(page.locator('.turn:not(.live)').first()).toContainText('CustomerWe miss too many cracks.')
  await expect(page.locator('.turn.live')).toBeVisible()
  const before = await page.locator('.turn:not(.live)').count()
  await button(page, 'Switch to me').click()
  await expect(page.locator('.turn').nth(before)).toContainText('Customer')
  await expect(page.locator('.turn').nth(before + 1)).toContainText('You')
  await button(page, 'Stop listening').click()
  await expect(button(page, 'Listen')).toBeVisible()
  await expect(block(page, 'photos')).toBeVisible()
  await expect(page.locator('.turn mark').first()).toContainText('crack')
  await under(page, 'What changed').click()
  await expect(page.locator('.under .quote').first()).toContainText('We miss too many cracks.')
  await under(page, 'AI cost').click()
  await expect(page.getByText('Listening', { exact: true })).toBeVisible()
})

test('leaving the meeting stops the microphone', async ({ page }) => {
  await newMeeting(page)
  await button(page, 'Listen').click()
  await button(page, 'Everyone agreed, start').click()
  await expect(button(page, 'Stop listening')).toBeVisible()
  await button(page, 'Switch to me').click()
  await page.getByRole('link', { name: 'Groundplan' }).click()
  await expect(button(page, 'Listen')).toBeVisible()
  await expect(page.locator('.turn')).toHaveCount(0)
  await expect(page.getByText('What did the customer say?')).toBeVisible()
})

test('a failed start turns the microphone off and says so', async ({ page }) => {
  await page.addInitScript(() => {
    const ask = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
    navigator.mediaDevices.getUserMedia = async (wanted) => {
      const stream = await ask(wanted)
      Object.assign(window, { tracks: stream.getTracks() })
      return stream
    }
  })
  await page.routeWebSocket(/listen$/, (socket) => socket.close({ code: 1011 }))
  await newMeeting(page)
  await button(page, 'Listen').click()
  await button(page, 'Everyone agreed, start').click()
  await expect(page.getByRole('alert')).toContainText('stopped listening')
  await expect(button(page, 'Listen')).toBeVisible()
  expect(await page.evaluate('tracks.map((t) => t.readyState)')).toEqual(['ended'])
})

test('a spoken sentence that can not be saved stays on the screen', async ({ page }) => {
  await page.routeWebSocket(/listen$/, (socket) =>
    socket.onMessage(() => {
      socket.send(JSON.stringify({ ready: true }))
      socket.send(JSON.stringify({ id: 'a', said: 'The password is welcome2024 for everybody' }))
      socket.send(JSON.stringify({ id: 'b', said: 'Send it by email' }))
      socket.send(JSON.stringify({ id: 'c', said: 'No, by SMS' }))
    }),
  )
  await newMeeting(page)
  await button(page, 'Listen').click()
  await button(page, 'Everyone agreed, start').click()
  await expect(page.getByRole('alert')).toContainText('This was not saved: “The password is welcome2024')
  await expect(page.locator('.turn').last()).toContainText('No, by SMS')
  await expect(page.locator('.turn').nth(-2)).toContainText('Send it by email')
})

test('the customer view says why it is still empty', async ({ page }) => {
  await page.goto('/')
  await button(page, 'For the customer').click({ force: true })
  await expect(page.getByRole('alert')).toContainText('There is no drawing to show the customer yet')
})

test('words typed during a drawing go into the next one', async ({ page }) => {
  await newMeeting(page)
  await say(page, 'Make it slow')
  await expect(page.getByText('Drawing. This takes')).toBeVisible()
  await say(page, 'Photos must stay inside the factory')
  await expect(page.locator('.turn mark', { hasText: 'Noted: Photos' })).toBeVisible()
  await expect(block(page, 'box')).toBeVisible({ timeout: 10_000 })
})

test('small talk changes nothing, and a wrong guess can be overruled', async ({ page }) => {
  await newMeeting(page)
  await say(page, 'Make it slow')
  await expect(page.getByText('Drawing. This takes')).toBeVisible()
  await say(page, 'The weather station feed is a hard requirement')
  await button(page, 'Draw anyway').click({ timeout: 10_000 })
  await expect(button(page, 'Draw anyway')).toBeHidden()
  await under(page, 'What changed').click()
  await expect(page.locator('.under .quote').first()).toContainText('weather station')
})

test('new drawings leave you alone: a held block, a lit row, the customer picture', async ({ page }) => {
  await newMeeting(page)
  await say(page, 'Make it slow')
  const box = (await block(page, 'results').boundingBox())!
  await page.mouse.move(box.x + 60, box.y + 20)
  await page.mouse.down()
  await page.mouse.move(box.x - 60, box.y + 100, { steps: 8 })
  const held = (await block(page, 'results').boundingBox())!
  await expect(page.getByText('Drawing. This takes')).toBeVisible()
  await expect(page.getByText('Drawing. This takes')).toBeHidden({ timeout: 10_000 })
  expect((await block(page, 'results').boundingBox())!).toEqual(held)
  await page.mouse.up()

  await under(page, 'Security').click()
  await button(page, 'Stolen photos').click()
  await say(page, 'Photos must stay inside the factory')
  await expect(block(page, 'box')).toBeVisible()
  await expect(button(page, 'Stolen photos')).toHaveAttribute('aria-pressed', 'true')

  await say(page, 'Make it slow again')
  await button(page, 'For the customer').click()
  await expect(block(page, 'looks')).toBeVisible()
  await expect(page.getByText('Drawing. This takes')).toBeHidden()
})

test('a serious hole stops the build file until I answer it', async ({ page }) => {
  await page.goto('/')
  await say(page, 'We miss cracks and want to share the photos')
  await expect(block(page, 'photos')).toContainText('Object storage')
  await button(page, 'Build file').click()
  await expect(page.locator('.serious')).toHaveCount(1)
  await expect(page.getByText('Anybody can open the photos.', { exact: true })).toBeVisible()
  await expect(page.getByText('No build file yet.')).toBeVisible()
  await button(page, 'Anybody can open the photos: do it').click()
  await expect(block(page, 'photos')).toContainText('Private storage')
  await button(page, 'Undo').click()
  await button(page, 'Accept this risk').click()
  await expect(page.getByText('You accepted this risk.')).toBeVisible()
  await expect(page.getByText('Not fully: you accepted a serious risk.')).toBeVisible()
  await expect(page.locator('.serious')).toHaveCount(1)
  const download = page.waitForEvent('download')
  await button(page, 'Build file').click()
  expect(await readFile(await (await download).path(), 'utf8')).toContain('Risks the engineer accepted')
})

test('a drawing that changes during the check keeps me on the page', async ({ page }) => {
  await page.goto('/')
  await say(page, 'We miss cracks, and we are slow')
  await expect(block(page, 'photos')).toBeVisible({ timeout: 10_000 })
  await expect(page.getByText('Reading up on')).toBeHidden({ timeout: 10_000 })
  const address = page.url()
  const meeting = `/api/meetings/${address.split('/').pop()}`
  await button(page, 'Build file').click()
  await expect(page.getByText('Trying to break this design')).toBeVisible()
  await page.request.post(`${meeting}/turns`, { data: { text: 'Photos must stay inside the factory' } })
  await page.request.post(`${meeting}/draw`)
  await expect(page.getByRole('alert')).toContainText('changed during the check')
  expect(page.url()).toBe(address)
  await expect(block(page, 'box')).toBeVisible()
})

test('without a microphone there is a message and no empty meeting', async ({ page }) => {
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('no', 'NotAllowedError'))
  })
  await page.goto('/')
  await button(page, 'Listen').click()
  await button(page, 'Everyone agreed, start').click()
  await expect(page.getByRole('alert')).toContainText('No microphone')
  expect(new URL(page.url()).hash).toBe('')
})

test('Ctrl and Enter twice draws once', async ({ page }) => {
  let draws = 0
  page.on('request', (r) => (draws += r.url().endsWith('/draw') ? 1 : 0))
  await page.goto('/')
  await page.getByLabel('What did the customer say?').fill('We miss cracks, go slow')
  await page.keyboard.press('Control+Enter')
  await page.keyboard.press('Control+Enter')
  await expect(block(page, 'photos')).toBeVisible()
  expect(draws).toBe(1)
  await expect(page.locator('.turn')).toHaveCount(1)
})

test('when drawing fails, the words are kept and can be drawn later', async ({ page }) => {
  await newMeeting(page)
  await say(page, 'please fail 401')
  await expect(page.getByRole('alert')).toContainText('did not accept the key')
  await expect(page.getByText('please fail 401')).toBeVisible()
  await expect(block(page, 'photos')).toBeVisible()
  await expect(button(page, 'Draw now')).toBeVisible()
  await say(page, 'It has to run inside the factory')
  await expect(block(page, 'box')).toBeVisible()
  await expect(page.getByRole('alert')).toBeHidden()
  await expect(button(page, 'Draw now')).toBeHidden()
})

test('a password is refused, and my text is not lost', async ({ page }) => {
  await newMeeting(page)
  await block(page, 'photos').click()
  await page.getByLabel('Your details').fill('password=hunter2')
  await button(page, 'Save').click()
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(page.getByLabel('Your details')).toHaveValue('password=hunter2')
  await page.reload()
  await expect(block(page, 'photos')).not.toContainText('hunter2')
})

test('no connection: it says so, and nothing is lost', async ({ page, context }) => {
  await newMeeting(page)
  const gap = async () => (await place(page, 'evals')).y - (await place(page, 'results')).y
  const before = await gap()
  await context.setOffline(true)
  const box = await place(page, 'evals')
  await page.mouse.move(box.x + 60, box.y + 20)
  await page.mouse.down()
  await page.mouse.move(box.x + 60, box.y + 160, { steps: 5 })
  await page.mouse.up()
  await expect(page.getByRole('alert')).toContainText('Could not reach')
  await expect.poll(gap).toBeCloseTo(before, 0)
  await page.getByLabel('What did the customer say?').fill('Something new')
  await button(page, 'Update the drawing').click()
  await expect(page.getByLabel('What did the customer say?')).toHaveValue('Something new')
})

test('leaving a meeting while it draws does not mix the two up', async ({ page }) => {
  await newMeeting(page)
  const url = page.url()
  await say(page, 'Go slow, it has to run inside the factory')
  await expect(page.getByText('Drawing. This takes')).toBeVisible()
  await page.getByRole('combobox', { name: 'Meeting' }).selectOption('')
  await expect(block(page, 'talk')).toBeVisible()
  await expect(page.getByText('Drawing. This takes')).toBeHidden()
  await page.waitForResponse((r) => r.url().endsWith('/draw'))
  await page.waitForResponse((r) => r.url().endsWith('/api/meetings'))
  await expect(block(page, 'talk')).toBeVisible()
  await expect(block(page, 'box')).toHaveCount(0)
  await page.goto(url)
  await expect(block(page, 'box')).toBeVisible()
})

test('open an older meeting, go back, and delete one', async ({ page }) => {
  await newMeeting(page)
  const id = page.url().split('/').pop()!
  await page.getByRole('link', { name: 'Groundplan' }).click()
  await page.getByRole('combobox', { name: 'Meeting' }).selectOption(id)
  await expect(block(page, 'photos')).toBeVisible()
  await page.goBack()
  await expect(block(page, 'talk')).toBeVisible()
  await page.goForward()
  await expect(block(page, 'photos')).toBeVisible()
  page.on('dialog', (dialog) => dialog.accept())
  await button(page, 'Delete').click()
  await expect(block(page, 'talk')).toBeVisible()
  await expect(page.locator(`option[value="${id}"]`)).toHaveCount(0)
  await page.goto(`/#/${id}`)
  await expect(page.getByRole('alert')).toContainText('exist any more')
})

test('the customer picture knows when it is old', async ({ page }) => {
  await newMeeting(page)
  await button(page, 'For the customer').click()
  await expect(block(page, 'insp')).toBeVisible()
  await button(page, 'For engineers').click()
  await block(page, 'photos').click()
  await page.getByLabel('Runs on').fill('Azure Blob Storage')
  await button(page, 'Save').click()
  await expect(block(page, 'photos')).toContainText('Azure')
  await button(page, 'For the customer').click()
  await expect(page.getByTitle('The design has changed since')).toBeVisible()
  await button(page, 'Update this picture').first().click()
  await expect(page.getByTitle('The design has changed since')).toBeHidden()
})

for (const [width, height] of [[1440, 900], [1024, 768], [760, 1000], [390, 844]])
  test(`nothing sticks out at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await newMeeting(page)
    const outside = () => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
    expect(await outside()).toBe(0)
    await block(page, 'find').click()
    expect(await outside()).toBe(0)
    await button(page, 'For the customer').click()
    await expect(block(page, 'insp')).toBeVisible()
    expect(await outside()).toBe(0)
  })

test('the next meeting goes on from this drawing, and forgets what I tell it to', async ({ page }) => {
  await newMeeting(page)
  const first = page.url()
  await button(page, 'Next meeting').dblclick()
  await expect(page.getByText('From earlier meetings')).toBeVisible()
  await expect(page.getByRole('option', { selected: true })).toContainText('Weld inspection, meeting 2')
  await expect(button(page, 'Next meeting')).toBeHidden()
  expect(page.url()).not.toBe(first)
  await expect(block(page, 'photos')).toBeVisible()

  await say(page, 'It has to run inside the factory')
  await expect(block(page, 'box')).toHaveClass(/lit/)
  await button(page, 'Forget: They miss cracks').click()
  await expect(page.getByText('From earlier meetings')).toBeHidden()

  await page.goto(first)
  await expect(page.getByText('We miss too many cracks in our welds')).toBeVisible()
  await expect(block(page, 'box')).toBeHidden()
})

test.describe('signed out', () => {
  test.use({ storageState: { cookies: [], origins: [] } })

  test('the first time, I make my account on the page', async ({ page }) => {
    await page.goto('http://127.0.0.1:8195')
    await page.getByLabel('Name').fill('Ada')
    await page.getByLabel('Password', { exact: true }).fill('four random words here')
    await page.getByLabel('The same password again').fill('four random words there')
    await button(page, 'Make my account').click()
    await expect(page.getByRole('alert')).toContainText('not the same')
    await page.screenshot({ path: 'node_modules/.tmp/first.png' })
    await page.getByLabel('The same password again').fill('four random words here')
    await button(page, 'Make my account').click()
    await expect(page.getByLabel('What did the customer say?')).toBeVisible()
    await button(page, 'Sign out').click()
    await expect(button(page, 'Sign in')).toBeVisible()
  })

  test('I sign in, and out again', async ({ page }) => {
    await page.goto('/')
    await page.getByLabel('Name').fill('Tester')
    await page.getByLabel('Password').fill('not my password')
    await button(page, 'Sign in').click()
    await expect(page.getByRole('alert')).toContainText('Wrong name or password')
    await page.getByLabel('Password').fill('four random words here')
    await button(page, 'Sign in').click()
    await expect(page.getByLabel('What did the customer say?')).toBeVisible()
    await button(page, 'Sign out').click()
    await expect(page.getByLabel('Password')).toBeVisible()
    await page.goto('/')
    await expect(page.getByLabel('Password')).toBeVisible()
  })
})
