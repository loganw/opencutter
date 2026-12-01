# SPDX-License-Identifier: GPL-3.0-or-later
"""Real Chrome entry-point checks; fake GATT only. Never accesses Bluetooth hardware."""
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

FAKE = r'''
window.bleWrites = [];
window.bleRequests = 0;
const chars = new Map();
function notify(uuid, text) {
  const c=chars.get(uuid), buffer=new TextEncoder().encode(text).buffer;
  queueMicrotask(()=>c?.handler?.({target:{value:new DataView(buffer)}}));
}
const reply='8dcf199a-30e7-4bd4-beb6-beb57dca866c';
const device={addEventListener:(name,cb)=>{device.lost=cb;},gatt:{
  connect:async()=>({getPrimaryService:async()=>({getCharacteristic:async uuid=>{
    if (!chars.has(uuid)) chars.set(uuid, {addEventListener:(name,cb)=>{chars.get(uuid).handler=cb;},startNotifications:async()=>{},
      writeValueWithResponse:async data=>{
        window.bleWrites.push([...data]); const s=new TextDecoder().decode(data);
        if(data[0]===27 && data[1]===5) notify(reply,'0\x03');
        else if(data[0]===27 && data[1]===21) notify(reply,' 7, 0\x03');
        else if(s==='FG\x03') notify(reply,'CAMEO 4 PLUS V1.20    \x03');
        else if(s==='U\x03') notify(reply,'7620,7420\x03');
      }});
    return chars.get(uuid);
  }})}), disconnect:()=>device.lost?.()
}};
Object.defineProperty(navigator,'bluetooth',{value:{requestDevice:async()=>{window.bleRequests++;return device;}}});
'''

def drop_file(page, text, name='dropped.svg', count=1, event='drop'):
    # Native browser File/DataTransfer objects exercise the window's drop handler.
    return page.evaluate("""({text,name,count,event}) => {
      const transfer = new DataTransfer();
      for(let i=0;i<count;i++) transfer.items.add(new File([text],name,{type:name.endsWith('.svg')?'image/svg+xml':'text/plain'}));
      return document.body.dispatchEvent(new DragEvent(event,{bubbles:true,cancelable:true,dataTransfer:transfer}));
    }""",{'text':text,'name':name,'count':count,'event':event})


def main():
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless=True)
        context=browser.new_context(viewport={'width':1360,'height':1040})
        context.add_init_script(FAKE)
        page=context.new_page(); errors=[]
        page.on('pageerror', lambda e:errors.append(str(e)))
        page.goto('http://127.0.0.1:8765')
        expect(page.get_by_role('heading',name='Print preview')).to_be_visible()
        assert page.evaluate('window.bleRequests')==0
        fixture=(Path(__file__).resolve().parents[1]/'fixtures/travel.svg').read_text()
        assert drop_file(page,fixture,event='dragenter') is False
        expect(page.locator('#dropHint')).to_be_visible()
        assert drop_file(page,fixture,event='dragover') is False
        drop_file(page,fixture,event='dragleave')
        expect(page.locator('#dropHint')).to_be_hidden()
        assert drop_file(page,fixture) is False  # prevent browser navigation
        expect(page.locator('#filename')).to_have_text('dropped.svg')
        expect(page.locator('#stats')).to_contain_text('2 open strokes')
        expect(page.locator('#stats')).to_contain_text('40.00 mm ink/cut')
        expect(page.locator('#width')).to_have_value('80.000')
        expect(page.locator('#height')).to_have_value('40.000')
        expect(page.locator('#send')).to_be_disabled()
        assert page.locator('#preview .ink').count()==2
        assert page.locator('#preview .travel').count()==3
        # Visibility and scrubbing change only the display, never the device/job.
        page.locator('#visibility').select_option('down')
        assert page.locator('#preview .ink').count()==2 and page.locator('#preview .travel').count()==0
        page.locator('#visibility').select_option('up')
        assert page.locator('#preview .ink').count()==0 and page.locator('#preview .travel').count()==3
        page.locator('#visibility').select_option('both')
        page.locator('#timeline').fill(str(2**.5*10+10))
        expect(page.locator('#sequenceStatus')).to_contain_text('Pen down · path 1 of 2')
        assert page.locator('#preview .ink').count()==1
        assert abs(float(page.locator('.tool-position').get_attribute('cx'))-20)<.001
        page.locator('#nextMove').click()
        expect(page.locator('#sequenceStatus')).to_contain_text('Pen up · path 2 of 2')
        page.locator('#timeline').fill('0')
        assert page.locator('#preview .ink').count()==0
        page.locator('#showAll').click()
        expect(page.locator('#sequenceStatus')).to_contain_text('Complete')
        page.locator('#optimize').check()
        expect(page.locator('#optimization')).to_contain_text('saved',timeout=10000)
        expect(page.locator('#optimization')).to_contain_text('vpype 2-opt')
        expect(page.locator('#send')).to_be_disabled()
        page.locator('#optimize').uncheck()
        expect(page.locator('#optimization')).to_have_text('Source order')
        assert page.evaluate('window.bleRequests')==0 and page.evaluate('window.bleWrites.length')==0
        # Invalid drops cannot arm a stale job; picker remains usable afterwards.
        drop_file(page,'not SVG','notes.txt')
        expect(page.locator('#error')).to_contain_text('Choose an SVG file')
        expect(page.locator('#send')).to_be_disabled()
        drop_file(page,fixture,count=2)
        expect(page.locator('#error')).to_contain_text('one SVG at a time')
        drop_file(page,'x'*2000001)
        expect(page.locator('#error')).to_contain_text('smaller than 2 MB')
        with page.expect_file_chooser() as chooser:
            page.locator('#openFile').click()
        chooser.value.set_files({'name':'picker.svg','mimeType':'image/svg+xml','buffer':fixture.encode()})
        expect(page.locator('#error')).to_be_empty()
        expect(page.locator('#filename')).to_have_text('picker.svg')
        assert page.url=='http://127.0.0.1:8765/'
        # Native dimension input drives actual server geometry.
        page.locator('#width').fill('40'); page.locator('#width').press('Tab')
        expect(page.locator('#height')).to_have_value('20.000')
        page.locator('#x').fill('390')
        expect(page.locator('#error')).to_contain_text('exceed')
        page.locator('#fit').click(); expect(page.locator('#error')).to_be_empty()
        page.locator('#original').click(); expect(page.locator('#width')).to_have_value('80.000')
        assert page.evaluate('window.bleWrites.length')==0
        # Mock-only status and send through the same buttons the user will use.
        page.locator('#sendTab').click()
        expect(page.locator('#sendPanel')).to_be_visible()
        expect(page.locator('#pagePanel')).to_be_hidden()
        page.locator('#connect').click()
        expect(page.locator('#device')).to_contain_text('V1.20',timeout=10000)
        assert page.evaluate('window.bleWrites')==[[27,5],[70,71,3]]
        page.locator('#loaded').check(); expect(page.locator('#send')).to_be_enabled()
        page.locator('#send').click(); expect(page.locator('#cancel')).to_be_enabled()
        expect(page.locator('#advancedSettings')).to_have_attribute('disabled','')
        expect(page.locator('#join')).to_be_disabled()
        drop_file(page,fixture,'blocked.svg')
        expect(page.locator('#error')).to_contain_text('current test finishes')
        expect(page.locator('#filename')).to_have_text('picker.svg')
        expect(page.locator('#device')).to_contain_text('Test finished',timeout=20000)
        writes=page.evaluate('window.bleWrites')
        commands=b''.join(bytes(w) for w in writes if w[0]!=27).split(b'\x03')
        assert [c for c in commands if c.startswith(b'D')]==[b'D200,600',b'D1000,1800']
        assert b'M1000,1400' in commands
        expect(page.locator('#send')).to_be_disabled()
        page.locator('#vinylSample').click(); expect(page.locator('#stats')).to_contain_text('2 closed contours')
        expect(page.locator('#send')).to_be_disabled()
        expect(page.locator('#optimize')).to_be_disabled()
        # Unitless SVG imports automatically and reports its assumed physical size.
        svg='<svg xmlns="http://www.w3.org/2000/svg" width="110" height="70" viewBox="0 0 110 70"><path d="M10 10 H30" fill="none" stroke="black"/></svg>'
        page.locator('#mode').select_option('pen')
        page.locator('#file').set_input_files({'name':'unitless.svg','mimeType':'image/svg+xml','buffer':svg.encode()})
        expect(page.locator('#error')).to_be_empty()
        expect(page.locator('#stats')).to_contain_text('SVG page 110.00 × 70.00 mm')
        expect(page.locator('#paperWidth')).to_have_value('110.000')
        expect(page.locator('#stats')).to_contain_text('Automatic size')
        bad=svg.replace('<path ','<path clip-path="url(#c)" ')
        page.locator('#file').set_input_files({'name':'clipped.svg','mimeType':'image/svg+xml','buffer':bad.encode()})
        expect(page.locator('#error')).to_contain_text('clip-path')
        assert page.locator('#preview .ink').count()==0
        # Prepared exports: wrappers/background never appear as machine paths.
        page.locator('#file').set_input_files(str(Path(__file__).resolve().parents[1]/'fixtures/page-wrappers.svg'))
        expect(page.locator('#stats')).to_contain_text('2 open strokes · 2 closed contours')
        expect(page.locator('#stats')).to_contain_text('Excluded the leading filled page background')
        expect(page.locator('#stats')).to_contain_text('Verified page clips/masks')
        assert page.locator('#preview .ink').count()==4
        expect(page.locator('#send')).to_be_disabled()
        page.locator('#optimize').check()
        expect(page.locator('#optimization')).to_contain_text('saved',timeout=10000)
        expect(page.locator('#optimization')).to_contain_text('vpype 2-opt')
        expect(page.locator('#sequenceStatus')).to_contain_text('Complete')
        expect(page.locator('#send')).to_be_disabled()
        page.locator('#timeline').fill('1')
        expect(page.locator('#sequenceStatus')).to_contain_text('Pen up')
        page.locator('#sample').click(); expect(page.locator('#stats')).to_contain_text('2 open strokes')
        page.locator('#pageTab').click()
        expect(page.locator('#pagePanel')).to_be_visible()
        page.locator('#fullMat').check()
        assert float(page.locator('#preview').get_attribute('viewBox').split()[2]) > 381
        page.locator('#fullMat').uncheck()
        page.screenshot(path='/tmp/opencutter-browser-preview.png',full_page=True)
        page.emulate_media(color_scheme='dark')
        page.screenshot(path='/tmp/opencutter-browser-dark.png',full_page=True)
        page.emulate_media(color_scheme='light')
        page.set_viewport_size({'width':390,'height':844})
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        assert not errors,errors
        # Host and Origin checks: an unrelated site cannot post artwork to the loopback helper.
        denied=context.request.post('http://127.0.0.1:8765/preview',data='{}',headers={'Origin':'https://example.com','Content-Type':'application/json'})
        assert denied.status==403
        browser.close()
        print('Chrome entry point passed: layout, dimensions, boundaries, picker/drop import, active-job drop guard, effect gate, fake-GATT read-only connect/send, mobile width, origin checks. No hardware accessed.')

if __name__=='__main__': main()
