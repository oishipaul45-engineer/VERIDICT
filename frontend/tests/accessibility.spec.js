import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const base = process.env.VERIDICT_TEST_FRONTEND || 'http://localhost:5173';

test.beforeEach(async ({ page }) => {
    const backend = process.env.VERIDICT_TEST_BACKEND;
    if (backend) await page.route('http://127.0.0.1:8000/**', route =>
        route.continue({ url: route.request().url().replace('http://127.0.0.1:8000', backend) }));
});

const instruments = [
    'Market Observatory',
    'Evidence DNA',
    'Sentinel',
    'Tribunal',
    'Forecast / Fracture',
    'ShockLab',
    'Portfolio',
    'Time Machine'
];

for (const [viewportName, viewport] of Object.entries({
    desktop: { width: 1280, height: 800 },
    mobile: { width: 390, height: 844 }
})) test(`${viewportName}: landing and eight research instruments`, async ({ page }) => {
    test.setTimeout(180000);
    await page.setViewportSize(viewport);

    const errors = [];
    const reports = [];

    page.on('pageerror', error => errors.push(error.message));

    await page.goto(base);
    await page.waitForTimeout(1500);

    async function audit(name) {
        const result = await new AxeBuilder({ page })
            .withTags([
                'wcag2a',
                'wcag2aa',
                'wcag21a',
                'wcag21aa',
                'wcag22aa'
            ])
            .analyze();

        reports.push({
            page: name,
            passedRules: result.passes.length,
            violations: result.violations.map(v => ({
                id: v.id,
                impact: v.impact,
                description: v.description,
                elements: v.nodes.length,
                targets: v.nodes.map(n => n.target)
            }))
        });
    }

    await expect(page.locator('main')).toBeVisible();
    await audit('Landing');

    for (let i = 0; i < instruments.length; i++) {
        await page.locator(i === 0 ? '.cinematic-menu' : '#menu').click();
        await page.locator('#directory .tile').nth(i).click();

        await page.waitForTimeout(1000);
        await expect(page.locator('main h1')).toContainText(instruments[i]);
        await audit(instruments[i]);
    }

    console.log('\n=== ACCESSIBILITY AUDIT ===');
    console.log(JSON.stringify(reports, null, 2));

    console.log('\n=== BROWSER ERRORS ===');
    console.log(JSON.stringify(errors, null, 2));

    console.log('\n=== SUMMARY ===');
    console.log('Pages audited:', reports.length);
    console.log('Total violations:', reports.reduce(
        (n, r) => n + r.violations.length, 0
    ));
    console.log('JavaScript errors:', errors.length);

    expect(errors).toEqual([]);
    expect(reports).toHaveLength(9);
    expect(reports.flatMap(r => r.violations)).toEqual([]);
});

test('instrument focus and narrow reflow', async ({ page }) => {
    for (const width of [640, 320]) {
        await page.setViewportSize({ width, height: 800 });
        await page.goto(base);
        await page.locator('.cinematic-menu').click();
        await page.locator('#directory .tile').first().click();
        await expect(page.locator('main h1')).toContainText('Market Observatory');
        await expect(page.locator('main')).toBeFocused();
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
        expect(overflow).toBeLessThanOrEqual(1);
    }
});

test('keyboard directory navigation and reduced motion', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto(base);
    await page.keyboard.press('Tab');
    await expect(page.locator('.skip-link')).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(page.locator('.cinematic-brand')).toBeFocused();
    const focusStyle = await page.locator('.cinematic-brand').evaluate(el => getComputedStyle(el).outlineStyle);
    expect(focusStyle).not.toBe('none');
    await page.keyboard.press('Shift+Tab');
    await expect(page.locator('.skip-link')).toBeFocused();
    await page.keyboard.press('Tab');
    await page.keyboard.press('Enter');
    await expect(page.locator('#directory')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.locator('#directory')).toBeHidden();
    await expect(page.locator('.cinematic-brand')).toBeFocused();
    expect(await page.evaluate(() => matchMedia('(prefers-reduced-motion: reduce)').matches)).toBe(true);
});


test('directory covers the header edge and password text is legible', async ({ page }) => {
    await page.goto(base);
    await page.locator('.cinematic-menu').click();
    const geometry = await page.evaluate(() => {
        const header = document.querySelector('header').getBoundingClientRect();
        const directory = document.querySelector('#directory').getBoundingClientRect();
        return { headerBottom: header.bottom, directoryTop: directory.top };
    });
    expect(geometry.directoryTop).toBeLessThanOrEqual(geometry.headerBottom);
    await page.evaluate(() => document.querySelector('#evaluator-dialog').showModal());
    const colors = await page.locator('#evaluator-password').evaluate(el => {
        const style = getComputedStyle(el);
        return { color: style.color, background: style.backgroundColor };
    });
    expect(colors.color).toBe('rgb(244, 240, 231)');
    expect(colors.background).toBe('rgb(25, 31, 35)');
});
