const {test}=require('node:test');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const path=require('node:path');
const {chromium}=require(process.env.DH_PLAYWRIGHT_MODULE || 'playwright');

test('DH Sync explorer, restart indication, retained selection, language/theme and mobile',async()=>{
  const child=spawn(process.env.DH_PYTHON || 'python3',['-u',path.join(__dirname,'browser_fixture.py')],{
    env:{...process.env,PYTHONPATH:path.join(__dirname,'../rootfs/app')},stdio:['ignore','pipe','inherit']
  });
  let browser;
  try {
    const [chunk]=await once(child.stdout,'data');
    const port=Number(String(chunk).trim());
    assert.ok(port>0);
    browser=await chromium.launch({executablePath:process.env.DH_CHROMIUM_PATH,headless:true,args:['--no-sandbox']});
    const page=await browser.newPage({viewport:{width:1250,height:800}});
    const errors=[];
    page.on('pageerror',e=>errors.push(String(e)));
    await page.goto('http://127.0.0.1:'+port+'/');
    await page.getByText('DH PVE Agent',{exact:true}).waitFor();
    assert.ok(await page.locator('#restart-warning').isVisible());
    const tree=page.locator('#tree');
    const product=tree.getByRole('treeitem').filter({hasText:'DH PVE Agent'}).first();
    await product.focus();
    await page.keyboard.press('ArrowRight');
    await tree.getByText('Пакеты',{exact:true}).waitFor();
    const pkg=tree.getByRole('treeitem').filter({hasText:'Пакеты'}).first();
    await pkg.focus();await page.keyboard.press('ArrowRight');
    await tree.getByText('pve.yaml',{exact:true}).waitFor();
    await tree.getByText('pve.yaml',{exact:true}).click();
    await page.locator('#detail-content').getByText('abc123',{exact:true}).first().waitFor();
    await page.locator('#sync').click();
    await page.waitForFunction(()=>document.querySelector('#restart-warning').hidden);
    assert.ok(await page.locator('#detail-content').getByText('abc123',{exact:true}).first().isVisible());
    assert.ok(await tree.getByText('pve.yaml',{exact:true}).isVisible());
    await page.locator('.dh-lib-ui-language').selectOption('en');
    await page.locator('#tree-title').getByText('Products',{exact:true}).waitFor();
    await page.locator('.dh-lib-ui-theme-select').selectOption('dark');
    assert.equal(await page.locator('html').getAttribute('data-dh-lib-ui-theme'),'dark');
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.locator('#detail').isVisible());
    await page.locator('#back').click();
    assert.ok(await tree.isVisible());
    await tree.getByText('pve.yaml',{exact:true}).click();
    assert.ok(await page.locator('#detail').isVisible());
    assert.equal(await tree.isVisible(),false);
    assert.deepEqual(errors,[]);
  } finally {if(browser)await browser.close();child.kill();}
});
