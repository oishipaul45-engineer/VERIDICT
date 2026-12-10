import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const base = process.env.VERIDICT_TEST_FRONTEND || 'http://localhost:5173';
const names = ['Market Observatory', 'Evidence DNA', 'Sentinel', 'Tribunal',
    'Forecast / Fracture', 'ShockLab', 'Portfolio', 'Time Machine'];
const history = {
    start: '2025-01-02', end: '2025-01-03', sessions: 2,
    company_value: 11000, market_value: 10200, company_return_pct: 10, market_return_pct: 2,
    highest_adjusted_price: 110, highest_date: '2025-01-03', lowest_adjusted_price: 100,
    lowest_date: '2025-01-02', largest_decline: { pct: 0, peak_date: '2025-01-02', lowest_date: '2025-01-02', recovery_date: null },
    sources: { provider: 'Fixture', company: 'Fixture company', market: 'Fixture market' }, limitations: 'Synthetic test data',
    observations: [
        { date: '2025-01-02', company: 100, market: 100, company_value: 10000, market_value: 10000, adjusted_price: 100 },
        { date: '2025-01-03', company: 110, market: 102, company_value: 11000, market_value: 10200, adjusted_price: 110 }
    ]
};

test.beforeEach(async ({ page }) => {
    await page.route('**/api/**', async route => {
        const path = new URL(route.request().url()).pathname;
        let body = {};
        if (path === '/api/market') body = [];
        else if (path === '/api/forecasts') body = { forecasts: [] };
        else if (path.startsWith('/api/history/')) body = history;
        else if (path === '/api/evidence/search') body = { results: [] };
        else if (path.startsWith('/api/accessibility-v15/explain/')) body = { explanation: 'ব্যাখ্যা পরীক্ষার তথ্য' };
        else if (path.startsWith('/api/evidence/explain/')) body = { text: 'हिंदी परीक्षण विवरण' };
        else if (path === '/api/auth/session') body = { authenticated: false };
        else return route.fulfill({ status: 503, headers: { 'access-control-allow-origin': '*' }, json: { detail: 'Fixture unavailable' } });
        await route.fulfill({ headers: { 'access-control-allow-origin': '*' }, json: body });
    });
    await page.goto(base);
});

async function openInstrument(page, index) {
    await page.locator(await page.locator('.cinematic-landing').count() ? '.cinematic-menu' : '#menu').click();
    await page.locator('#directory .tile').nth(index).click();
    await expect(page.locator('main h1')).toContainText(names[index]);
}

test('all screens have unique ids, landmarks, named controls and distinct titles', async ({ page }) => {
    await expect(page.locator('html')).toHaveAttribute('lang', 'en');
    await expect(page.locator('main')).toHaveCount(1);
    for (let i = 0; i < names.length; i++) {
        await openInstrument(page, i);
        await expect(page).toHaveTitle(new RegExp(names[i].replace('/', '\\/')));
        await expect(page.locator('main')).toBeFocused();
        const duplicates = await page.locator('[id]').evaluateAll(nodes => {
            const ids = nodes.map(node => node.id);
            return ids.filter((id, index) => ids.indexOf(id) !== index);
        });
        expect(duplicates).toEqual([]);
        await expect(page.locator('#workspace-select select')).toHaveCount(2);
    }
});

for (const width of [320, 360, 390, 768, 1024, 1440]) {
    test(`all instrument screens reflow at ${width}px`, async ({ page }) => {
        await page.setViewportSize({ width, height: 900 });
        for (let i = 0; i < names.length; i++) {
            await openInstrument(page, i);
            expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), names[i]).toBeLessThanOrEqual(1);
        }
    });
}

test('history chart has a keyboard-operated value selector and a data table', async ({ page }) => {
    await openInstrument(page, 7);
    await expect(page.locator('#history-chart svg')).toBeVisible();
    await page.getByText('Explore historical values with keyboard or table').click();
    const slider = page.getByRole('slider', { name: 'Historical observation' });
    await slider.focus();
    await page.keyboard.press('End');
    await expect(slider).toHaveAttribute('aria-valuetext', /3 Jan 2025.*11,000/);
    await expect(page.locator('#history-hover')).toContainText('11,000');
    await expect(page.getByRole('table', { name: 'Historical investment comparison in Indian rupees' })).toBeVisible();
    await expect(page.locator('.history-data tbody tr')).toHaveCount(2);
    await expect(page.locator('[data-period="10Y"]')).toHaveAttribute('aria-pressed', 'true');
    await page.locator('[data-period="1M"]').click();
    await expect(page.locator('[data-period="1M"]')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.locator('[data-period="10Y"]')).toHaveAttribute('aria-pressed', 'false');
    await expect(page.locator('.chapter')).toHaveCSS('opacity', '1');
    await page.locator('#history-summary').evaluate(el => Promise.all(
        el.getAnimations({ subtree: true }).map(animation => animation.finished.catch(() => {}))
    ));
    const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
    expect(result.violations).toEqual([]);
});

test('keyboard opens directory, changes a native selector and restores focus on Escape', async ({ page }) => {
    await page.locator('.cinematic-menu').focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('#directory')).toBeVisible();
    const sector = page.locator('#directory-select select').first();
    await expect(sector).toBeFocused();
    await sector.press('ArrowDown');
    await expect(page.locator('#directory-subject')).not.toBeEmpty();
    await page.keyboard.press('Escape');
    await expect(page.locator('#directory')).toBeHidden();
    await expect(page.locator('.cinematic-menu')).toBeFocused();
});

test('text-spacing overrides preserve narrow-screen reading and controls', async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 800 });
    await openInstrument(page, 4);
    await page.addStyleTag({ content: '* { line-height: 1.5 !important; letter-spacing: .12em !important; word-spacing: .16em !important; } p { margin-bottom: 2em !important; }' });
    await expect(page.locator('#f21-run')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
});

test('zoom-equivalent viewport and dialog focus remain usable', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await openInstrument(page, 4);
    for (const zoom of [2, 4]) {
        await page.setViewportSize({ width: 1280 / zoom, height: 900 });
        await expect(page.locator('#f21-run')).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
    }
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.locator('#f21-run').focus();
    await page.evaluate(() => document.querySelector('#evaluator-dialog').showModal());
    await expect(page.locator('#evaluator-dialog')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.locator('#evaluator-dialog')).not.toBeVisible();
    await expect(page.locator('#f21-run')).toBeFocused();
});

test('upload validation identifies inputs and announces the error', async ({ page }) => {
    await openInstrument(page, 0);
    await openInstrument(page, 1);
    const file = page.locator('#ev-file');
    await expect(file).toHaveAccessibleName('Upload evidence document');
    await page.locator('#ev-upload').click();
    await expect(file).toHaveAttribute('aria-invalid', 'true');
    await expect(page.locator('#ev-source')).toHaveAttribute('aria-invalid', 'true');
    await expect(page.locator('#ev-output')).toHaveAttribute('aria-live', 'polite');
    await expect(page.locator('#ev-output')).toContainText('Choose a document');
});

test('empty evidence and network errors are announced', async ({ page }) => {
    await openInstrument(page, 1);
    await page.locator('#ev-query').fill('revenue');
    await page.locator('#ev-search').click();
    await expect(page.locator('#ev-output')).toContainText('No matching indexed passages');
    await expect(page.locator('#ev-output')).toHaveAttribute('aria-live', 'polite');
    await page.route('**/api/evidence/search', route => route.fulfill({ status: 503, headers: { 'access-control-allow-origin': '*' }, json: { detail: 'Unavailable' } }));
    await page.locator('#ev-search').click();
    await expect(page.locator('#ev-output')).toContainText('HTTP 503');
});

test('security loading and quarantine are announced without relying on colour', async ({ page }) => {
    let release;
    const wait = new Promise(resolve => { release = resolve; });
    await page.route('**/api/security-v20/inspect', async route => {
        await wait;
        await route.fulfill({ headers: { 'access-control-allow-origin': '*' }, json: {
            decision: 'quarantined', source: { status: 'unverified' },
            security: { status: 'quarantined', flags: ['instruction_override'] }, audit_id: 'test'
        } });
    });
    await openInstrument(page, 2);
    await page.locator('#s20-inspect').click();
    await expect(page.locator('#s20-output')).toHaveText('Verifying evidence and security controls...');
    await expect(page.locator('#s20-output')).toHaveAttribute('aria-live', 'polite');
    release();
    await expect(page.locator('#s20-output')).toContainText('QUARANTINED');
    await expect(page.locator('#s20-output')).toContainText('instruction_override');
});

test('translated explanations carry their language and are not automatically spoken', async ({ page }) => {
    await page.addInitScript(() => { window.__speechCalls = 0; window.speechSynthesis.speak = () => window.__speechCalls++; });
    await page.reload();
    await openInstrument(page, 0);
    await openInstrument(page, 4);
    await page.locator('#v15-language').selectOption('bn');
    await expect(page.locator('#v15-output')).toHaveAttribute('lang', 'bn');
    await expect(page.locator('#v15-output')).toContainText('ব্যাখ্যা');
    expect(await page.evaluate(() => window.__speechCalls)).toBe(0);
});
