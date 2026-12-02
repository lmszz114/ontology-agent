const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1280, height: 720 } });
  for (const s of ['title','steps','compare','end']) { await p.goto('file://'+__dirname+'/scenes.html?s='+s); await p.waitForTimeout(300); await p.screenshot({ path: 'out/'+s+'.png' }); }
  const ctx = await b.newContext({ viewport: { width: 1280, height: 720 }, recordVideo: { dir: 'vterm', size: { width: 1280, height: 720 } } });
  const v = await ctx.newPage(); await v.goto('file://'+__dirname+'/scenes.html?s=term'); await v.waitForTimeout(600);
  const L = [
   '<span class="p">$</span> uv run python -m apps.jsm_intake --site $JSM_SITE --project $JSM_PROJECT \\',
   '    --situation demo/situations/payment-not-delivered.yaml --approve slack --interval 10',
   'JSM 프로젝트 (키 가림)를 10초마다 조회한다. 새 티켓을 기다린다', '',
   '새 티켓 1건: (티켓 키 가림). 진단을 시작한다', '',
   '승인 대기: 사건 INC-f5ca4416da01',
   "  A15 (AR-9b77f773f6db): 승인을 기다리는 팀 ['TM05']",
   "  A10 (AR-33ef49994464): 승인을 기다리는 팀 ['TM06']",
   '<span class="d">   ... 슬랙에서 승인권자가 누르기를 기다린다 ...</span>', '',
   '승인 대기: 사건 INC-f5ca4416da01',
   "  A10 (AR-33ef49994464): 승인을 기다리는 팀 ['TM06']",
   "사건 INC-f5ca4416da01: 원인 C02, 담당 TM03, 절차 ['P1', 'P6', 'P10']",
   '댓글을 남긴 티켓: (티켓 키 가림). 비용 $0.00343'];
  await v.evaluate(async (L) => { await window.play(L.slice(0,2), 250); }, L); await v.waitForTimeout(900);
  await v.evaluate(async (L) => { await window.play(L.slice(2,5), 900); }, L); await v.waitForTimeout(700);
  await v.evaluate(async (L) => { await window.play(L.slice(5,10), 500); }, L); await v.waitForTimeout(2200);
  await v.evaluate(async (L) => { await window.play(L.slice(10), 650); }, L); await v.waitForTimeout(3000);
  await ctx.close(); await b.close();
})();
