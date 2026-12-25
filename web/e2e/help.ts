import { type Page, expect } from '@playwright/test'

export const block = (page: Page, id: string) => page.locator(`.react-flow [data-part="${id}"]`)
export const arrow = (page: Page, from: string, to: string) => page.locator(`[data-arrow="${from}>${to}"]`)
export const side = (page: Page, name: 'Interview' | 'Your changes') => page.getByRole('tab', { name })
export const under = (page: Page, name: string) =>
  page.getByRole('tablist', { name: 'Look closer' }).getByRole('tab', { name })
export const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true })

export async function say(page: Page, text: string) {
  await side(page, 'Interview').click()
  await page.getByLabel('What did the customer say?').fill(text)
  await page.getByRole('button', { name: /^(Draw it|Update the drawing|Add this too)$/ }).click()
}

export async function newMeeting(page: Page) {
  await page.goto('/')
  await say(page, 'We miss too many cracks in our welds')
  await expect(block(page, 'photos')).toBeVisible()
  await expect(page.getByText('Reading up on')).toBeHidden()
}

export async function drag(page: Page, id: string, dx: number, dy: number) {
  const box = (await block(page, id).boundingBox())!
  const saved = page.waitForResponse((r) => r.url().endsWith('/edits'))
  await page.mouse.move(box.x + 60, box.y + 20)
  await page.mouse.down()
  await page.mouse.move(box.x + 60 + dx / 2, box.y + 20 + dy / 2, { steps: 5 })
  await page.mouse.move(box.x + 60 + dx, box.y + 20 + dy, { steps: 5 })
  await page.mouse.up()
  await saved
  return box
}
