import { test, expect } from '@playwright/test';

const base = process.env.VERIDICT_TEST_FRONTEND || 'http://localhost:5173';

test('official evidence treats provider fields as text and rejects unsafe source links', async ({ page }) => {
    const payload = '<img src=x onerror="window.__injected=1">';
    const sources = [
        'javascript:alert(1)',
        'https://www.nseindia.com.evil.example/report.pdf',
        'https://name@www.nseindia.com/report.pdf',
        'https://www.nseindia.com:8443/report.pdf',
        'https://www.nseindia.com/report.pdf'
    ];
    await page.route('**/api/**', async route => {
        const pathname = new URL(route.request().url()).pathname;
        let body = {};
        if (pathname === '/api/market') body = [];
        if (pathname === '/api/forecasts') body = { forecasts: [] };
        if (pathname === '/api/auth/session') body = { authenticated: false };
        if (pathname === '/api/official-v16/status') body = { documents: payload, screened_passages: 0, quarantined_passages: 0 };
        if (pathname === '/api/official-v16/search') body = { evidence: sources.map((url, i) => ({
            publisher: payload, page: payload, text: payload, id: `id-${i}`, url
        })) };
        await route.fulfill({ headers: { 'access-control-allow-origin': '*' }, json: body });
    });
    await page.goto(base);
    await page.locator('.cinematic-menu').click();
    await page.locator('#directory .tile').nth(1).click();
    await expect(page.locator('#v16-stats')).toContainText(payload);
    await page.locator('#v16-search').click();
    await expect(page.locator('#v16-output article')).toHaveCount(sources.length);
    await expect(page.locator('#v16-output img')).toHaveCount(0);
    await expect(page.locator('#v16-output a')).toHaveCount(1);
    await expect(page.locator('#v16-output a')).toHaveAttribute('href', 'https://www.nseindia.com/report.pdf');
    expect(await page.evaluate(() => window.__injected)).toBeUndefined();
});

test('calendar does not interpret provider date values as markup or attributes', async ({ page }) => {
    const payload = '2025-01-01" onfocus="window.__injected=1';
    await page.route('**/api/**', async route => {
        const pathname = new URL(route.request().url()).pathname;
        let body = {};
        if (pathname === '/api/market') body = [];
        if (pathname === '/api/forecasts') body = { forecasts: [] };
        if (pathname === '/api/auth/session') body = { authenticated: false };
        if (pathname.startsWith('/api/calendar/available/')) body = {
            start: payload, end: payload, years: ['2025</option><img src=x onerror=window.__injected=1>'], months: []
        };
        await route.fulfill({ headers: { 'access-control-allow-origin': '*' }, json: body });
    });
    await page.goto(base);
    await page.locator('.cinematic-menu').click();
    await page.locator('#directory .tile').nth(7).click();
    await expect(page.locator('#calendar-start')).toBeVisible();
    await expect(page.locator('#calendar-start')).not.toHaveAttribute('onfocus');
    await page.locator('[data-mode="year"]').click();
    await expect(page.locator('#calendar-fields img')).toHaveCount(0);
    expect(await page.evaluate(() => window.__injected)).toBeUndefined();
});
