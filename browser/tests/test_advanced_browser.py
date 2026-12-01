# SPDX-License-Identifier: GPL-3.0-or-later
"""Advanced controls through actual Chrome upload; no device access."""
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from test_browser import drop_file


def main():
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless=True)
        context=browser.new_context(viewport={'width':1360,'height':1000})
        context.add_init_script("window.bleRequests=0;Object.defineProperty(navigator,'bluetooth',{value:{requestDevice:async()=>{window.bleRequests++;throw Error('No hardware in this test');}}});")
        page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto('http://127.0.0.1:8765')
        expect(page.locator('#advanced')).not_to_have_attribute('open','')
        source='<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="70mm" viewBox="0 0 100 70"><g id="First"><path d="M10 10H30 M20 10H40 M40 10H50" fill="none" stroke="black"/></g><g id="Second"><path d="M20 30L30 30.02L40 30" fill="none" stroke="red"/></g></svg>'
        drop_file(page,source)
        expect(page.locator('#stats')).to_contain_text('4 open strokes')
        page.locator('#advanced summary').click()
        expect(page.locator('#layerChoices input')).to_have_count(2)
        expect(page.locator('#colorChoices input')).to_have_count(2)
        page.locator('#detectDuplicates').check()
        expect(page.locator('#cleanupStats')).to_contain_text('10.00 mm duplicate/overlapping linework detected')
        page.locator('#removeDuplicates').check()
        expect(page.locator('#stats')).to_contain_text('60.00 mm ink/cut')
        page.locator('#join').check()
        expect(page.locator('#stats')).to_contain_text('2 open strokes')
        expect(page.locator('#cleanupStats')).to_contain_text('2 joins')
        page.locator('#simplify').check()
        expect(page.locator('#cleanupStats')).to_contain_text('9 → 4 vertices')
        page.locator('#showOriginal').check()
        expect(page.locator('#preview .original-path')).to_have_count(4)
        page.get_by_role('button',name='Move Second earlier').click()
        expect(page.locator('#penPasses li').first).to_contain_text('Second')
        page.locator('#colorChoices input').last.uncheck()
        expect(page.locator('#stats')).to_contain_text('1 open strokes')
        page.locator('#allLayers').click()
        expect(page.locator('#stats')).to_contain_text('2 open strokes')
        page.locator('#estimateTime').check()
        expect(page.locator('#timeEstimate')).to_contain_text('uncalibrated model')
        page.locator('#measuredSeconds').fill('120')
        page.locator('#calibrateTime').click()
        expect(page.locator('#timeEstimate')).to_contain_text('2.0 min · measured calibration')
        page.locator('#resetAdvanced').click()
        expect(page.locator('#stats')).to_contain_text('4 open strokes')
        expect(page.locator('#estimateTime')).not_to_be_checked()
        expect(page.locator('#preview .original-path')).to_have_count(0)
        # Nontrivial clip requires the explicit Advanced switch, then trim correctly.
        clipped='<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="70mm" viewBox="0 0 100 70"><defs><clipPath id="c"><circle cx="50" cy="30" r="20"/></clipPath></defs><path d="M10 30H90" fill="none" stroke="black" clip-path="url(#c)"/></svg>'
        drop_file(page,clipped)
        expect(page.locator('#error')).to_contain_text('clip-path')
        page.locator('#applyEffects').check()
        expect(page.locator('#error')).to_be_empty()
        expect(page.locator('#stats')).to_contain_text('40.00 mm ink/cut')
        assert page.locator('#preview .ink').get_attribute('points')=='30,30 70,30'
        expect(page.locator('#send')).to_be_disabled()
        # Default sample restores the exact, guarded two-stroke job; never connects.
        page.locator('#sample').click()
        expect(page.locator('#stats')).to_contain_text('2 open strokes')
        expect(page.locator('#applyEffects')).not_to_be_checked()
        expect(page.locator('#send')).to_be_disabled()
        page.screenshot(path='/tmp/opencutter-advanced-preview.png',full_page=True)
        page.emulate_media(color_scheme='dark');page.screenshot(path='/tmp/opencutter-advanced-dark.png',full_page=True)
        page.set_viewport_size({'width':390,'height':844})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert page.evaluate('window.bleRequests')==0
        assert not errors,errors
        browser.close();print('Advanced Chrome entry point passed: cleanup, selection/order, timing/calibration, clipping, reversibility, mobile width; no hardware accessed.')

if __name__=='__main__':main()
