/* Product screens and interactions. Loaded after the core SPA script. */
function modalityName(kind) {
  return ({ct:'CT',mri:'MRI',xray:'Рентген',us:'Хэт авиан'})[kind] || kind;
}

function setNav(view) {
  document.querySelectorAll('.nav[data-view]').forEach(b => b.classList.toggle('active', b.dataset.view === view));
  main.classList.toggle('report-page', view === 'reports');
  main.classList.toggle('doctor-mode', view === 'doctor');
  const titles={dashboard:'Хяналтын самбар',analysis:'Шинжилгээ',history:'Шинжилгээний түүх',reports:'Тайлан',assistant:'AI туслах',models:'AI загварууд',research:'Судалгааны үр дүн',datasets:'Өгөгдлийн багц',system:'Системийн ажиллагаа',doctor:'Эмчийн самбар',staff:'Эмчийн бүртгэл',settings:'Тохиргоо'};
  if($('pageTitle')) $('pageTitle').textContent=titles[view]||'MedSegAssist';
}

function toggleSidebar(){
  document.body.classList.toggle('sidebar-collapsed');
  if(window.matchMedia('(max-width:760px)').matches) document.body.classList.toggle('mobile-menu-open');
  const titles={dashboard:'Хяналтын самбар',analysis:'Шинжилгээ',history:'Шинжилгээний түүх',reports:'Тайлан',assistant:'AI туслах',models:'AI загварууд',research:'Судалгааны үр дүн',datasets:'Өгөгдлийн багц',system:'Системийн ажиллагаа',doctor:'Эмчийн самбар',staff:'Эмчийн бүртгэл',settings:'Тохиргоо'};
  const title=$('pageTitle'), eyebrow=$('pageEyebrow');
  if(title) title.textContent=titles[view]||'MedSegAssist';
  if(eyebrow) eyebrow.textContent=view==='doctor'?'ЭМЧИЙН АЖИЛЫН ОРЧИН':'MEDSEGASSIST';
}

function toggleSidebar(){
  document.body.classList.toggle('sidebar-collapsed');
  if(window.matchMedia('(max-width:760px)').matches) document.body.classList.toggle('mobile-menu-open');
}

async function boot() {
  try {
    const u = await api('/api/me');
    currentUser = u;
    if (u?.name === 'admin' || u?.name === 'doctor') {
      localStorage.setItem('medseg-last-login', u.name);
    }
    document.body.classList.remove('signedout');
    $('doctorNav').hidden = u.role !== 'doctor';
    $('staffNav').hidden = u.role !== 'doctor';
    const roleName = ({doctor:'Эмч',user:'Хэрэглэгч',guest:'Зочин'})[u.role] || 'Хэрэглэгч';
    $('identity').innerHTML = `<strong>${u.role==='guest'?'Демо зочин':esc(u.name)}</strong><span>${roleName}</span>`;
    const theme = localStorage.getItem('medseg-theme') || 'light';
    document.documentElement.dataset.theme = theme;
    if (u.role === 'doctor') renderDoctorDashboard(); else dashboard();
  } catch { loginPage(); }
}

function loginPage() {
  stop(); currentUser = null; document.body.classList.add('signedout');
  const storedName = localStorage.getItem('medseg-last-login');
  const loginName = storedName === 'admin' || storedName === 'doctor' ? storedName : '';
  main.innerHTML = `<section class="auth-layout"><div class="auth-story"><a class="brand auth-brand"><span class="brand-mark">M</span><span>MedSegAssist<small>IMAGE WORKSPACE</small></span></a><div class="eyebrow">ЭМНЭЛГИЙН ДҮРС · ХИЙМЭЛ ОЮУН</div><h1>Дүрсийг ойлгох шинэ боломж</h1><p>Эмнэлгийн дүрсийн сегментчилэл, судалгааны үр дүн болон хиймэл оюуны тайлбарыг нэг орчинд.</p><img src="/ai-medical.svg" alt="MedSegAssist AI дүрслэл"><span class="research-disclaimer">Судалгааны зориулалттай. Эцсийн оношийг эмч гаргана.</span></div><section class="auth-card surface"><div class="eyebrow">НЭВТРЭХ</div><h2>Тавтай морилно уу</h2><p>Эмнэлгийн дүрс шинжилгээний ухаалаг ажлын орчинд нэвтэрнэ үү.</p><form id="auth"><label>Хэрэглэгчийн нэр<input name="name" autocomplete="username" value="${loginName}" list="loginNames" required><datalist id="loginNames"><option value="admin"><option value="doctor"></datalist></label><label>Нууц үг<span class="password-line"><input id="authPassword" name="password" type="password" autocomplete="current-password" minlength="6" placeholder="6-аас дээш тэмдэгт" required><button type="button" onclick="togglePassword()">Харах</button></span></label><button class="primary full" type="submit">Системд нэвтрэх</button></form><button id="registerLogin" type="button" class="full" style="margin-top:8px">Шинэ хэрэглэгч бүртгүүлэх</button><button id="guestLogin" type="button" class="full" style="margin-top:12px">Зочиноор шууд турших</button><p class="research-disclaimer">Демо горимд бүртгэл шаардлагагүй. Зөвхөн таних мэдээлэлгүй судалгааны зураг ашиглана уу.</p><a href="/demo.html">Нэвтрэхгүйгээр жишээ ба төхөөрөмжийн AI үзэх</a></section></section>`;
  $('registerLogin').onclick = async () => {
    if(!$('auth').reportValidity())return;
    const button=$('registerLogin');button.disabled=true;
    try { const form=new FormData($('auth')); await api('/api/register',{method:'POST',body:form});await api('/api/login',{method:'POST',body:form});await boot(); }
    catch(err){fail(err);button.disabled=false;}
  };
  $('guestLogin').onclick = async () => {
    const button = $('guestLogin'); button.disabled = true; button.textContent = 'Холбогдож байна…';
    try { await api('/api/guest', {method:'POST'}); await boot(); }
    catch (err) { window.location.assign('/demo.html'); }
  };
  $('auth').onsubmit = async e => { e.preventDefault(); try { const form=new FormData(e.currentTarget); await api('/api/login',{method:'POST',body:form}); localStorage.setItem('medseg-last-login', String(form.get('name')).trim().toLowerCase()); fail({message:'Системд амжилттай нэвтэрлээ.'}); boot(); } catch(err) { fail(err); } };
}

function togglePassword() { const input=$('authPassword'); if(input) input.type=input.type==='password'?'text':'password'; }

function barChart(rows, valueKey, labelKey) {
  const max=Math.max(1,...rows.map(r=>Number(r[valueKey])||0));
  return `<div class="bar-chart">${rows.map(r=>`<div class="bar-column"><b>${Number(r[valueKey])||0}</b><i style="--bar-height:${Math.max(3,((Number(r[valueKey])||0)/max)*100)}%"></i><small>${esc(String(r[labelKey]||'').slice(-5))}</small></div>`).join('')}</div>`;
}

function enhanceReportDetails(study) {
  const side=document.querySelector('.report-side');
  if(side){
    const existing=side.querySelector('.ai-study-summary');
    if(!existing){
      const block=document.createElement('section');
      block.className='ai-study-summary';
      block.innerHTML=`<div class="eyebrow">AI ДҮГНЭЛТ</div><p>${esc(study.genai_summary||study.report||'AI дүгнэлт бүрдүүлж байна.')}</p><small>Загварын сегментацийн үр дүн · эмнэлзүйн онош биш</small>`;
      side.insertBefore(block, side.querySelector('.notice')||side.firstChild);
    }
  }
  document.querySelectorAll('.report-side .finding').forEach((node,index)=>{
    const dot=node.querySelector('.finding-dot');
    if(dot) dot.style.background=['#14b8a6','#3b82f6','#f59e0b','#ef4444','#8b5cf6','#ec4899'][index%6];
  });
  const findings=study.findings||[];
  if(findings.length){
    const side=document.querySelector('.report-side');
    if(side && !side.querySelector('.overlay-legend')){
      const legend=document.createElement('section');
      legend.className='overlay-legend';
      legend.innerHTML=`<div class="eyebrow">Давхарласан бүс</div>${findings.map((f,i)=>`<div class="overlay-legend-row"><i style="background:${['#14b8a6','#3b82f6','#f59e0b','#ef4444','#8b5cf6','#ec4899'][i%6]}"></i><span>${esc(f.mn)}</span><b>${Math.round((f.score||0)*100)}%</b></div>`).join('')}`;
      const notice=side.querySelector('.notice');
      side.insertBefore(legend, notice||null);
    }
  }
}

async function renderDoctorDashboard() {
  stop(); reportOnly=false; setNav('doctor');
  try {
    rows=await api('/api/studies');
    const pending=rows.filter(r=>r.status==='review');
    const errors=rows.filter(r=>r.status==='error');
    const approved=rows.filter(r=>r.status==='approved');
    const rejected=rows.filter(r=>r.status==='rejected');
    const recent=rows.filter(r=>['approved','rejected'].includes(r.status)).slice(0,3);
    main.innerHTML=`
      <section class="doctor-hero doctor-hero-polish">
        <div class="doctor-hero-copy">
          <div class="eyebrow">ЭМЧИЙН АЖЛЫН ОРЧИН</div>
          <h1>Эмчийн хяналтын самбар</h1>
          <p>Шинжилгээгээ хянаж, эмнэлзүйн тайлангаа шийдвэрлээд клиник урсгалаа удирдана уу.</p>
          <div class="doctor-hero-actions">
            <button class="primary" onclick="list(false)">Бүх шинжилгээ</button>
            <button onclick="list(true)">Тайлангийн жагсаалт</button>
          </div>
        </div>
        <div class="doctor-hero-status">
          <span class="status-pulse"></span>
          <strong>${pending.length}</strong>
          <small>Хяналт хүлээж буй</small>
        </div>
      </section>
      <div class="doctor-metrics doctor-metrics-polish">
        <article><div class="metric-icon pending">⌛</div><div><span>Хяналт хүлээж буй</span><strong>${pending.length}</strong></div></article>
        <article><div class="metric-icon approved">✓</div><div><span>Батлагдсан тайлан</span><strong>${approved.length}</strong></div></article>
        <article><div class="metric-icon rejected">↩</div><div><span>Татгалзсан</span><strong>${rejected.length}</strong></div></article>
        <article><div class="metric-icon errors">!</div><div><span>Алдаатай</span><strong>${errors.length}</strong></div></article>
      </div>
      <section class="doctor-queue doctor-queue-polish">
        <div class="queue-heading">
          <div><div class="eyebrow">ӨНӨӨДРИЙН ӨРСӨЛДӨӨН</div><h2>Эмчийн шийдвэр хүлээж буй кейсүүд</h2></div>
          <span class="queue-count">${pending.length} кейс</span>
        </div>
        ${pending.length?pending.map(r=>`
          <article class="queue-row">
            <img class="queue-thumb" src="/api/studies/${encodeURIComponent(r.id)}/image/original" alt="${types[r.kind]} шинжилгээ" onerror="this.style.display='none'">
            <div class="queue-info"><strong>${esc(r.id)}</strong><span>${types[r.kind]} · ${esc(r.created)}</span></div>
            <div class="queue-findings">${r.findings.length} илэрц</div>
            <button class="primary" onclick="view('${esc(r.id)}')">Нээж хянах →</button>
          </article>`).join(''):'<div class="queue-empty"><span>✓</span><strong>Хяналт хүлээсэн кейс алга</strong><p>Шинжилгээ амжилттай дуусахад энд гарч ирнэ.</p></div>'}
      </section>
      ${errors.length?`<section class="doctor-errors doctor-errors-polish">
        <div class="queue-heading"><div><div class="eyebrow">АНХААРАХ ШИНЖИЛГЭЭ</div><h2>Боловсруулалтын алдаа</h2></div><span class="error-count">${errors.length} кейс</span></div>
        ${errors.map(r=>`<article class="error-row"><img class="error-thumb" src="/api/studies/${encodeURIComponent(r.id)}/image/original" alt="" onerror="this.style.display='none'"><span class="error-mark">!</span><div class="queue-info"><strong>${esc(r.id)} · ${types[r.kind]}</strong><span>${esc(r.error||'Зургийг боловсруулах үед алдаа гарлаа.')}</span></div><button onclick="retry('${esc(r.id)}')">Дахин ажиллуулах</button></article>`).join('')}
      </section>`:''}
      <section class="doctor-recent doctor-recent-polish">
        <div class="queue-heading"><div><div class="eyebrow">СҮҮЛИЙН ҮЙЛ ЯВЦ</div><h2>Сүүлийн шийдвэрүүд</h2></div><button onclick="list(true)">Бүх тайлан →</button></div>
        <div class="recent-grid">${recent.map(r=>`<button class="recent-case" onclick="view('${esc(r.id)}')"><img src="/api/studies/${encodeURIComponent(r.id)}/image/original" alt="" onerror="this.style.display='none'"><span class="recent-kind">${types[r.kind]}</span><strong>${esc(r.id)}</strong><span>${esc(r.created)}</span><i class="pill pill-${esc(r.status)}">${states[r.status]}</i></button>`).join('')||'<div class="queue-empty">Одоогоор шийдвэрлэсэн тайлан алга.</div>'}</div>
      </section>`;
  } catch(e) { fail(e); }
}

async function doctorDashboard() {
  return renderDoctorDashboard();
}

async function dashboard() {
  stop(); setNav('dashboard');
  main.innerHTML=`<div class="page-head reference-page-head"><div><div class="eyebrow">МЕДСЕГЕССИСТ · ДҮРС ОНОШИЛГОО</div><h1>Хяналтын самбар</h1><p>Системийн бодит мэдээллийг ачаалж байна.</p></div></div><div class="dashboard-stats dashboard-skeleton">${Array.from({length:3},()=>'<article><i></i><b></b><small></small></article>').join('')}</div>`;
  try {
    const [d,s]=await Promise.all([api('/api/dashboard'),api('/api/system')]);
    const kindRows=Object.entries(d.by_kind||{ct:0,mri:0,xray:0,us:0});
    const kindLabels={ct:'CT',mri:'MRI',xray:'Рентген',us:'US'};
    const maxKind=Math.max(1,...kindRows.map(([,v])=>Number(v)||0));
    main.innerHTML=`
      <div class="page-head reference-page-head">
        <div><div class="eyebrow">MEDSEGASSIST · ДҮРС ОНОШИЛГОО</div><h1>Хяналтын самбар</h1><p>Системд бүртгэгдсэн бодит шинжилгээний мэдээлэл.</p></div>
        <button class="primary icon-only-action" onclick="upload()" aria-label="Шинэ шинжилгээ">＋</button>
      </div>
      <div class="reference-stat-grid">
        <article class="reference-stat"><span class="reference-stat-icon">▤</span><div><small>Нийт шинжилгээ</small><strong>${d.total||0}</strong></div></article>
        <article class="reference-stat"><span class="reference-stat-icon">◷</span><div><small>Хүлээгдэж буй</small><strong>${d.pending||0}</strong></div></article>
        <article class="reference-stat"><span class="reference-stat-icon">✓</span><div><small>Хянагдсан</small><strong>${d.reviewed||0}</strong></div></article>
      </div>
      <section class="surface reference-chart-card">
        <h2>Шинжилгээний төрөл (тоон дүнгээр)</h2>
        <div class="reference-chart" aria-label="Шинжилгээний төрлөөр тоон дүн">
          ${kindRows.map(([kind,value])=>`<div class="reference-bar-column"><strong>${Number(value)||0}</strong><i style="height:${Math.max(4,(Number(value)||0)/maxKind*180)}px"></i><span>${kindLabels[kind]||kind}</span></div>`).join('')}
        </div>
      </section>
      <section class="surface reference-table-card">
        <div class="reference-table-head"><h2>Сүүлийн шинжилгээнүүд</h2><button onclick="list(false)">Бүгдийг харах →</button></div>
        ${d.recent?.length?`<div class="table-wrap"><table><thead><tr><th>Зураг / ID</th><th>Төрөл</th><th>Огноо</th><th>Төлөв</th><th></th></tr></thead><tbody>${d.recent.map(r=>`<tr><td><img class="history-thumb" src="/api/studies/${encodeURIComponent(r.id)}/image/original" alt="" onerror="this.style.display='none'"><strong class="id-cell">${esc(r.id)}</strong></td><td>${modalityName(r.kind)}</td><td>${esc(r.created)}</td><td><span class="pill pill-${esc(r.status)}">${states[r.status]||esc(r.status)}</span></td><td><button class="small-button" onclick="view('${esc(r.id)}')">Нээх</button></td></tr>`).join('')}</tbody></table></div>`:'<div class="empty-state"><strong>Одоогоор шинжилгээ бүртгэгдээгүй байна.</strong><button class="primary" onclick="upload()">Шинэ шинжилгээ эхлүүлэх</button></div>'}
      </section>`;
  } catch(e) { fail(e); }
}

async function historyPage() {
  stop(); reportOnly=false; setNav('history');
  try { rows=await api('/api/studies'); main.innerHTML=`<div class="page-head"><div><div class="eyebrow">КЕЙСИЙН БҮРТГЭЛ</div><h1>Шинжилгээний түүх</h1><p>Өмнөх шинжилгээг хайж, шүүж, PDF тайланг тус бүрээр нь татна.</p></div><button class="primary icon-only-action" onclick="upload()" aria-label="Шинэ шинжилгээ">＋</button></div><section class="surface list-surface"><div class="list-toolbar"><h2>${rows.length} бүртгэл</h2><div class="filters"><input id="q" placeholder="Шинжилгээний дугаараар хайх" oninput="drawHistory()"><input id="dateFilter" type="date" onchange="drawHistory()"><select id="sortOrder" onchange="drawHistory()"><option value="new">\u0428\u0438\u043d\u044d\u044d\u0441 \u0445\u0443\u0443\u0447\u0438\u043d\u0440\u0443\u0443</option><option value="old">\u0425\u0443\u0443\u0447\u043d\u0430\u0430\u0441 \u0448\u0438\u043d\u044d\u0440\u04af\u04af</option></select><select id="kind" onchange="drawHistory()"><option value="">Бүх төрөл</option>${Object.entries({ct:'CT',mri:'MRI',xray:'Рентген',us:'Хэт авиан'}).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select><select id="status" onchange="drawHistory()"><option value="">Бүх төлөв</option>${Object.entries(states).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select></div></div><div id="history-table"></div></section>`; drawHistory(); }
  catch(e){fail(e);}
}
function drawHistory() {
  const host=$('history-table'); if(!host)return; const q=$('q').value.trim().toLowerCase(),kind=$('kind').value,status=$('status').value,date=$('dateFilter').value,order=$('sortOrder').value;
  const items=rows.filter(r=>(!q||r.id.toLowerCase().includes(q))&&(!kind||r.kind===kind)&&(!status||r.status===status)&&(!date||r.created.slice(0,10)===date)).sort((a,b)=>order==='old'?a.created.localeCompare(b.created):b.created.localeCompare(a.created));
  host.innerHTML=items.length?`<div class="table-wrap"><table><thead><tr><th>ЗУРАГ / ДУГААР</th><th>ТӨРӨЛ</th><th>ЭРХТЭН</th><th>ОГНОО</th><th>ТӨЛӨВ</th><th>ЭМЧ</th><th>ҮЙЛДЭЛ</th></tr></thead><tbody>${items.map(r=>`<tr><td><img class="history-thumb" src="/api/studies/${encodeURIComponent(r.id)}/image/original" alt="" onerror="this.style.display='none'"><strong>${esc(r.id)}</strong></td><td>${modalityName(r.kind)}</td><td>${esc(r.organ||'Автоматаар')}</td><td>${esc(r.created)}</td><td><span class="pill pill-${esc(r.status)}">${states[r.status]||r.status}</span></td><td>${esc(r.reviewer||'Хүлээгдэж буй')}</td><td><button class="small-button" onclick="view('${esc(r.id)}')">Нээх</button><a class="small-button" href="/api/studies/${encodeURIComponent(r.id)}/report.pdf">PDF</a><button class="small-button" onclick="removeStudy('${esc(r.id)}')">Устгах</button></td></tr>`).join('')}</tbody></table></div>`:'<div class="empty-state"><strong>Одоогоор шинжилгээ бүртгэгдээгүй байна.</strong><button class="primary" onclick="upload()">Шинэ шинжилгээ эхлүүлэх</button></div>';
}
async function removeStudy(id){if(!confirm('Та энэ шинжилгээг устгахдаа итгэлтэй байна уу?'))return;try{await api('/api/studies/'+encodeURIComponent(id),{method:'DELETE'});fail({message:'Шинжилгээ амжилттай устлаа.'});historyPage()}catch(e){fail(e)}}

async function research() {
  setNav('research'); try {
    const d=await api('/api/research'); const names={ct:'CT',mri:'MRI',xray:'Рентген',us:'Хэт авиан'};
    const scoreKey='дундаж Dice',kindKey='зураг',modelKey='загвар';
    const total=Object.values(d.modalities).reduce((a,b)=>a+b,0);
    main.innerHTML=`<div class="page-head"><div><div class="eyebrow">СУДАЛГААНЫ ТАЙЛАН</div><h1>Судалгааны үр дүн ба AI загварын үнэлгээ</h1><p>Туршилтын CSV-д хадгалсан бодит хэмжилтүүд.</p></div><button onclick="presentation()">Танилцуулгын горим</button></div><div class="research-stats"><article><span>Train + test жишээ</span><strong>${total.toLocaleString()}</strong><small>Baseline болон guided-ийг давхар тоолоогүй</small></article><article><span>Дүрсийн төрөл</span><strong>${Object.keys(d.modalities).length}</strong><small>CT · MRI · Рентген · Хэт авиан</small></article><article><span>Вебэд суулгасан загвар</span><strong>4</strong><small>U-Net + ResNet34</small></article><article><span>Сургалтын үе</span><strong>30</strong><small>README-д тэмдэглэсэн</small></article></div><section class="surface research-overview"><img src="/ai-medical.svg" alt="Судалгааны AI дүрслэл"><div><div class="eyebrow">ЗАГВАРЫН Урсгал</div><h2>Оролт → Урьдчилсан боловсруулалт → U-Net → Маск → Тайлан</h2><div class="research-diagram" aria-label="Судалгааны загварын урсгал"><span>Оролт</span><i>→</i><span>Боловсруулалт</span><i>→</i><span>U-Net</span><i>→</i><span>Маск</span></div></div></section><section class="surface research-results"><div class="research-results-head"><div><div class="eyebrow">ҮНЭЛГЭЭНИЙ CSV</div><h2>Baseline ба чиглүүлэгч масктай загвар</h2></div><span class="model-badge">Судалгааны прототип</span></div><div class="research-result-grid">${d.models.map(r=>`<article class="research-result-card"><div class="research-result-top"><span class="research-kind">${names[r[kindKey]]||r[kindKey]}</span><strong>${esc(r[modelKey])}</strong></div><div class="research-score"><span>Дундаж Dice</span><b>${Number(r[scoreKey]||0).toFixed(3)}</b></div></article>`).join('')}</div><p class="research-note">Dice нь тестийн өгөгдөл дээрх маскны давхцал болохоос өвчтөний оношийн магадлал биш.</p><details><summary>Dice, IoU болон аргын тайлбар</summary><p>Dice нь таамагласан ба бодит маскны давхцлыг хэмжинэ. IoU нь огтлолцлыг нэгдэлд харьцуулна. Organ-guided арга нь эх дүрсний хамт чиглүүлэгч маскны мэдээлэл ашиглана.</p></details></section><p class="privacy-note">Эх сурвалж: results_mc.csv ба test_summary.csv. Клиникийн баталгаажуулалт биш.</p>`;
  }catch(e){fail(e)}
}

async function modelsPage(){setNav('models');try{const [s,r]=await Promise.all([api('/api/system'),api('/api/research')]);const names={ct:'CT сегментчиллийн загвар',mri:'Тархины MRI загвар',xray:'Рентген сегментчиллийн загвар',us:'Элэгний хэт авианы загвар'};main.innerHTML=`<div class="page-head"><div><div class="eyebrow">ЗАГВАРЫН САН</div><h1>AI загварууд</h1><p>Загварын бэлэн байдлыг серверийн файл болон судалгааны үнэлгээнээс уншив.</p></div></div><div class="model-grid">${Object.entries(s.models).map(([k,m])=>{const rs=r.models.filter(row=>row['зураг']===k);return `<article class="surface model-card"><img src="/api/gallery/${k}" alt="${names[k]} жишээ зураг"><span class="model-symbol">${modalityName(k)}</span><h2>${names[k]}</h2><p>${esc(s.architecture)} · ${esc(s.input_size)}</p><strong class="model-file-state ${s.weights[k]?'ready':'missing'}">${s.weights[k]?'Бэлэн':'Файл байхгүй'}</strong><small>${esc(m.file)} · ${(m.size_bytes/1048576).toFixed(1)} MB</small><small>${m.classes} гаралтын индекс · ${s.device}</small><div>${rs.map(x=>`${esc(x['загвар'])}: ${Number(x['дундаж Dice']||0).toFixed(3)}`).join(' · ')||'Dice үнэлгээ байхгүй'}</div><details><summary>Хязгаарлалт</summary><p>Судалгааны загвар. Эмнэлзүйн хэрэглээнд баталгаажаагүй; оролтын зураг, өгөгдлийн ялгаа үр дүнд нөлөөлж болно.</p></details></article>`}).join('')}</div>`}catch(e){fail(e)}}

async function datasetsPage(){setNav('datasets');try{const d=await api('/api/research');const data=[['xray','ChestX-Det','13 ангилал'],['ct','FLARE PancancerCTSeg','9 ангилал'],['mri','Medical Segmentation Decathlon · Task01 BrainTumour','Тархины хавдрын сегментчилэл'],['us','Annotated Ultrasound Liver','2 ангилал']];main.innerHTML=`<div class="page-head"><div><div class="eyebrow">СУДАЛГААНЫ ӨГӨГДӨЛ</div><h1>Сургалтын өгөгдлийн багцууд</h1><p>CSV-д бүртгэсэн жишээний тоо. Өвчтөний тоо  эх сурвалжид тусдаа баталгаажаагүй.</p></div></div><div class="dataset-grid">${data.map(([k,n,desc])=>`<article class="surface dataset-card"><img src="/api/gallery/${k}" alt="${n} дүрсний жишээ"><div><span class="eyebrow">${modalityName(k)}</span><h2>${n}</h2><p>${desc}</p><strong>${(d.modalities[k]||0).toLocaleString()} сургалт + тестийн жишээ</strong><small>Өгөгдөл ашиглах лицензийг эх сурвалжаас нягтална уу.</small></div></article>`).join('')}</div><p class="privacy-note">Зураг, зүслэг болон өвчтөний тоог хооронд нь нэгтгэн тайлбарлаагүй.</p>`}catch(e){fail(e)}}

async function systemPage(){setNav('system');try{const [s,d]=await Promise.all([api('/api/system'),api('/api/dashboard')]);const info=[['Backend','Ажиллаж байна','FastAPI · '],['SQLite',`${d.total} шинжилгээ`,'SQLite бүртгэл'],['AI загвар',`${Object.values(s.weights).filter(Boolean).length} / 4 бэлэн`,'Файлын бодит шалгалт'],['Тооцоолох төхөөрөмж',s.device,'PyTorch'],['AI туслах',s.ollama.online?'Сервер бэлэн':'Төхөөрөмжийн AI','Ollama холболтгүй бол төлбөргүй браузерийн AI ашиглана. Ерөнхий асуулт болон сонгосон кейсийн тайлбар']];main.innerHTML=`<div class="page-head"><div><div class="eyebrow">СИСТЕМИЙН ТӨЛӨВ</div><h1>Систем хэрхэн ажилладаг вэ?</h1><p>Системийн бүтэц ба үйлчилгээний төлөв.</p></div></div><div class="system-status-grid">${info.map(([a,b,c])=>`<article class="surface system-status"><span>${a}</span><strong>${b}</strong><small>${esc(c)}</small></article>`).join('')}</div><div class="system-flow">${[['Хэрэглэгч','Дүрс сонгож шинжилгээ эхлүүлнэ'],['FastAPI','Файл, эрхийг шалгаж хадгална'],['Урьдчилсан боловсруулалт','Дүрс болон чиглүүлэгч маск бэлтгэнэ'],['U-Net + ResNet34','Сургасан жингээр сегментчилнэ'],['Үр дүн','Маск, давхарласан дүрс, тайлан үүсгэнэ'],['AI туслах','Асуултад хариулж, сонгосон кейсийн мэдээллийг тайлбарлана'],['Эмчийн хяналт','Тэмдэглэл ба шийдвэр хадгална']].map(([a,b],i)=>`<button class="flow-step" onclick="this.classList.toggle('expanded')"><i>${i+1}</i><strong>${a}</strong><span>${b}</span></button>`).join('')}</div>`}catch(e){fail(e)}}


async function settingsPage(){setNav('settings');try{const s=await api('/api/system');const theme=localStorage.getItem('medseg-theme')||'light';main.innerHTML=`<div class="page-head"><div><div class="eyebrow">ХУВИЙН ТОХИРГОО</div><h1>Системийн тохиргоо</h1></div></div><section class="surface settings-panel"><h2>Харагдац</h2><button onclick="toggleTheme('light')">Цайвар горим</button> <button onclick="toggleTheme('dark')">Харанхуй горим</button><p>Одоогийн горим: ${theme==='dark'?'Харанхуй':'Цайвар'}</p><h2>Нууц үг солих</h2><form class="password-form" onsubmit="changePassword(event)"><label>Одоогийн нууц үг<input name="current_password" type="password" required></label><label>Шинэ нууц үг<input name="new_password" type="password" minlength="6" maxlength="128" required></label><button class="primary">Нууц үг шинэчлэх</button></form><h2>AI туслахын төлөв</h2><p><b>${s.ollama.online?'\u0410\u0436\u0438\u043b\u043b\u0430\u0436 \u0431\u0430\u0439\u043d\u0430':'\u0422\u04af\u0440 \u0445\u043e\u043b\u0431\u043e\u043b\u0442\u0433\u04af\u0439 \u0431\u0430\u0439\u043d\u0430'}</b> - Асуултад хариулж, сонгосон кейсийн мэдээллийг тайлбарлана</p><button onclick="systemPage()">Холболтын дэлгэрэнгүй</button></section>`}catch(e){fail(e)}}
function toggleTheme(mode){const next=mode||(document.documentElement.dataset.theme==='dark'?'light':'dark');document.documentElement.dataset.theme=next;localStorage.setItem('medseg-theme',next);const label=$('themeLabel'),icon=$('themeIcon');if(label)label.textContent=next==='dark'?'Light':'Dark';if(icon)icon.textContent=next==='dark'?'☀':'☾';document.querySelector('meta[name="theme-color"]')?.setAttribute('content',next==='dark'?'#0b1120':'#f4f8fb')}
async function doctorAccounts(){setNav('staff');try{const users=await api('/api/clinic/users');main.innerHTML=`<div class="page-head"><div><div class="eyebrow">ЭРХИЙН УДИРДЛАГА</div><h1>Эмчийн бүртгэл</h1><p>Эмчийн эрх олгох, шинэ эмч нэмэх эсвэл бүртгэлийг хаана.</p></div></div><section class="surface settings-panel"><h2>Бүртгэлтэй хэрэглэгч</h2>${users.map(u=>`<article class="user-row"><div><strong>${esc(u.name)}</strong><span>${u.role==='doctor'?'Эмч':'Хэрэглэгч'}</span></div>${u.role==='doctor'?(u.name===currentUser?.name?'<small>Та</small>':`<button class="danger-button" onclick="deleteDoctor('${esc(u.name)}')">Бүртгэл хаах</button>`):`<button onclick="setDoctorRole('${esc(u.name)}','doctor')">Эмчийн эрх өгөх</button>`}</article>`).join('')}<h2>Шинэ эмч нэмэх</h2><form class="password-form" onsubmit="createDoctor(event)"><label>Нэвтрэх нэр<input name="name" minlength="3" maxlength="40" pattern="[A-Za-z0-9]+" placeholder="Жишээ: doctor2" required></label><label>Эхний нууц үг<input name="password" type="password" minlength="6" maxlength="128" required></label><button class="primary">Бүртгэл үүсгэх</button></form></section>`}catch(e){fail(e)}}
async function createDoctor(e){e.preventDefault();try{await api('/api/clinic/doctors',{method:'POST',body:new FormData(e.currentTarget)});fail({message:'Шинэ эмчийн бүртгэл үүслээ.'});doctorAccounts()}catch(err){fail(err)}}
async function deleteDoctor(name){if(!confirm(`${name} эмчийн бүртгэлийг хаах уу?`))return;try{await api('/api/clinic/doctors/'+encodeURIComponent(name),{method:'DELETE'});doctorAccounts()}catch(e){fail(e)}}
async function setDoctorRole(name,role){const form=new FormData();form.append('name',name);form.append('role',role);try{await api('/api/clinic/role',{method:'POST',body:form});doctorAccounts()}catch(e){fail(e)}}
async function changePassword(e){e.preventDefault();try{await api('/api/password',{method:'POST',body:new FormData(e.currentTarget)});fail({message:'Нууц үг амжилттай шинэчлэгдлээ.'});e.currentTarget.reset()}catch(err){fail(err)}}

async function demoPage(){setNav('demo');main.innerHTML=`<div class="page-head"><div><div class="eyebrow">ТАНИЛЦУУЛГЫН ЖИШЭЭ</div><h1>Туршилтын горим</h1><p>Бодит загвараар урьдчилан боловсруулж хадгалсан жишээний гаралт.</p></div><button onclick="presentation()">Танилцуулгын горим</button></div><div class="demo-grid">${Object.entries({ct:'CT',mri:'MRI',xray:'Рентген',us:'Хэт авиан'}).map(([k,v])=>`<article class="surface demo-card"><img src="/api/demo/${k}" alt="${v} урьдчилан боловсруулсан жишээ"><div><span class="eyebrow">УРЬДЧИЛАН БОЛОВСРУУЛСАН</span><h2>${v}</h2><p>Жишээ зураг; шинэ кейсийн inference биш.</p><a class="small-button" href="/api/demo/${k}" download="medseg-demo-${k}.png">Жишээг татах</a></div></article>`).join('')}</div><p class="privacy-note">Амьд CT шинжилгээнд .nii эсвэл .nii.gz эзлэхүүн файл шаардана. Эдгээр demo зургийг шинэ AI үр дүн мэт харуулахгүй.</p>`}
function presentation(){document.body.classList.toggle('presentation');if(!document.fullscreenElement)document.documentElement.requestFullscreen?.().catch(()=>{});else document.exitFullscreen?.()}

let activeChatId=null;
let browserChatHistory=[];
function openStudyChat(studyId) {
  sessionStorage.setItem('medseg-chat-study', studyId);
  chatPage(null, studyId);
}
async function chatPage(chatId=null, preferredStudyId=null){
  setNav('assistant');
  try {
    const [chatsList,studiesList]=await Promise.all([api('/api/chats'),api('/api/studies')]);
    rows=studiesList;
    const selectedStudyId=preferredStudyId||sessionStorage.getItem('medseg-chat-study')||'';
    if(preferredStudyId) sessionStorage.setItem('medseg-chat-study', preferredStudyId);
    const active=chatId||chatsList[0]?.id||null;
    const chat=active?await api('/api/chats/'+encodeURIComponent(active)):null;
    activeChatId=active;
    const messageHtml=chat?.messages?.map(m=>`<article class="chat-message ${m.role}"><b>${m.role==='assistant'?'AI \u0442\u0443\u0441\u043b\u0430\u0445':'\u0422\u0430'}</b><p>${esc(m.content)}</p>${m.role==='assistant'?'<button onclick="copyAnswer(this)">\u0425\u0443\u0443\u043b\u0430\u0445</button>':''}</article>`).join('')||'';
    const suggestions=['CT \u0437\u0430\u0433\u0432\u0430\u0440 \u044f\u043c\u0430\u0440 \u044d\u0440\u0445\u0442\u043d\u0438\u0439\u0433 \u044f\u043b\u0433\u0430\u0434\u0430\u0433 \u0432\u044d?','Dice \u04af\u0437\u04af\u04af\u043b\u044d\u043b\u0442 \u0433\u044d\u0436 \u044e\u0443 \u0432\u044d?','\u0421\u0435\u0433\u043c\u0435\u043d\u0442\u0447\u0438\u043b\u0441\u044d\u043d \u043c\u0430\u0441\u043a \u044e\u0443\u0433 \u0445\u0430\u0440\u0443\u0443\u043b\u0434\u0430\u0433 \u0432\u044d?','\u0417\u0430\u0433\u0432\u0430\u0440\u044b\u043d \u0445\u044f\u0437\u0433\u0430\u0430\u0440\u043b\u0430\u043b\u0442 \u044e\u0443 \u0432\u044d?'];
    const welcome=chat?.messages?.length?'':`<div class="chat-welcome"><div class="chat-welcome-art"><img src="/ai-medical.svg" alt="AI дүрс шинжилгээний зураг"><span>ДҮРСИЙН ШИНЖИЛГЭЭ</span></div><div class="chat-welcome-copy"><strong>Танд юугаар туслах вэ?</strong><p>Шинжилгээгээ сонгож үр дүнгээ тайлбарлуулах эсвэл дүрс оношилгоо, судалгааны талаар асуугаарай.</p><div class="chat-suggestions">${suggestions.map(q=>`<button type="button" onclick="chatAsk(this)">${q}</button>`).join('')}</div></div></div>`;
    main.innerHTML=`<div class="page-head ai-page-head"><div class="ai-page-title"><span class="ai-avatar" aria-hidden="true">✦</span><div><div class="eyebrow">ЭМЧИЙН УХААЛАГ ТУСЛАХ</div><h1>AI туслах</h1><p>Ерөнхий асуулт асуух эсвэл сонгосон шинжилгээгээ тайлбарлуулаарай.</p></div></div><div class="head-actions"><button onclick="retryLastChat()">↻ Дахин хариулт</button><button onclick="clearChat()">Чат цэвэрлэх</button><button onclick="location.href='/demo.html#ai'">Төхөөрөмжийн AI</button><button class="primary" onclick="newChat()">＋ Шинэ яриа</button></div></div><div class="chat-layout"><aside class="surface chat-list"><div class="chat-history-heading"><strong>Ярианы түүх</strong></div>${chatsList.map(c=>`<button class="chat-history-item" onclick="chatPage('${esc(c.id)}')">${esc(c.title)}</button>`).join('')||'<p class="muted">Өмнөх яриа алга.</p>'}</aside><section class="surface chat-main"><div class="chat-messages" id="chat-messages">${messageHtml}${welcome}</div><form class="chat-compose" onsubmit="sendChat(event)"><label>AI хөдөлгүүр<select name="engine"><option value="browser"${location.hostname.endsWith(".vercel.app")?" selected":""}>Төхөөрөмжийн Qwen (үнэгүй)</option><option value="server"${!location.hostname.endsWith(".vercel.app")?" selected":""}>Серверийн Ollama</option></select></label><small>Төхөөрөмжийн AI эхний удаа ~512 MB загвар татна. Яриа зөвхөн энэ табд хадгалагдана. Хариултыг эмнэлзүйн шийдвэрт ашиглахгүй.</small><label>Тайлбарлах шинжилгээ<select name="study_id"><option value="">Шинжилгээ сонгох (сонголтоор)</option>${rows.filter(r=>r.status!=='processing').map(r=>`<option value="${esc(r.id)}"${r.id===selectedStudyId?' selected':''}>${esc(r.id)} · ${modalityName(r.kind)}</option>`).join('')}</select></label><textarea name="message" placeholder="Сонгосон шинжилгээг тайлбарла эсвэл асуултаа бичнэ үү…" required maxlength="2000"></textarea><button class="primary">Илгээх</button></form></section></div>`;
  }catch(e){fail(e)}
}
async function newChat(){browserChatHistory=[];try{const c=await api('/api/chats',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({})});chatPage(c.id)}catch(e){fail(e)}}
async function clearChat(){
  browserChatHistory=[];
  if(!activeChatId){chatPage();return;}
  if(!confirm('Одоогийн чатны бүх мессежийг устгах уу?'))return;
  try{
    await api('/api/chats/'+encodeURIComponent(activeChatId),{method:'DELETE'});
    activeChatId=null;
    await newChat();
  }catch(e){fail(e)}
}
async function retryLastChat(){
  const messages=document.querySelectorAll('#chat-messages .chat-message.user p');
  const last=messages[messages.length-1]?.textContent?.trim();
  if(!last){fail({message:'Дахин илгээх асуулт олдсонгүй.'});return;}
  const textarea=document.querySelector('.chat-compose textarea');
  if(textarea){textarea.value=last;textarea.closest('form')?.requestSubmit();}
}
function chatAsk(button){const input=document.querySelector('.chat-compose textarea');if(input){input.value=button.textContent;input.focus()}}
async function sendChat(e){
  e.preventDefault();
  const form=e.currentTarget,message=form.message.value.trim();
  if(!message)return;
  if(form.engine?.value==='browser'){
    const send=form.querySelector('button'),host=$('chat-messages');
    if(send.disabled)return;
    const user=document.createElement('article');user.className='chat-message user';user.innerHTML='<b>Та</b><p></p>';user.querySelector('p').textContent=message;host.append(user);
    const assistant=document.createElement('article');assistant.className='chat-message assistant';assistant.innerHTML='<b>Qwen · төхөөрөмжийн AI</b><p></p>';host.append(assistant);
    const paragraph=assistant.querySelector('p'),title=assistant.querySelector('b');
    const checked=verifiedResearchAnswer(message);
    if(checked){title.textContent='Төслийн шалгасан тайлбар';paragraph.textContent=checked;form.message.value='';host.scrollTop=host.scrollHeight;return;}
    if(form.study_id.value){
       const selected=rows.find(r=>r.id===form.study_id.value);
       if(selected){title.textContent='Сонгосон кейсийн хадгалсан үр дүн';paragraph.textContent=selected.report||'Шинжилгээний баталгаажсан гаралт хараахан алга.';paragraph.textContent+=' Энэ нь генератив онош биш.';form.message.value='';host.scrollTop=host.scrollHeight;return;}
    }
    send.disabled=true;browserChatHistory.push({role:'user',content:message});
    try{let partial='';const answer=await runBrowserAI(browserChatHistory,t=>{if(!partial)paragraph.textContent=t;},t=>{partial+=t;paragraph.textContent=partial;host.scrollTop=host.scrollHeight;});paragraph.textContent=answer;browserChatHistory.push({role:'assistant',content:answer});form.message.value='';}
    catch(err){browserChatHistory.pop();paragraph.textContent=err.message;}
    finally{send.disabled=false;host.scrollTop=host.scrollHeight;}
    return;
  }
  if(form.study_id.value) sessionStorage.setItem('medseg-chat-study', form.study_id.value);
  const send=form.querySelector('button');send.disabled=true;
  let answer;
  try{
    if(!activeChatId){
      const created=await api('/api/chats',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({title:message.slice(0,60)})});
      activeChatId=created.id;
    }
    const host=$('chat-messages');
    const user=document.createElement('article');user.className='chat-message user';user.innerHTML=`<b>\u0422\u0430</b><p>${esc(message)}</p>`;host.append(user);
    const assistant=document.createElement('article');assistant.className='chat-message assistant';assistant.innerHTML='<b>AI \u0442\u0443\u0441\u043b\u0430\u0445</b><p>\u0425\u0430\u0440\u0438\u0443 \u0431\u0438\u0447\u0438\u0436 \u0431\u0430\u0439\u043d\u0430...</p>';host.append(assistant);
    answer=assistant.querySelector('p');host.scrollTop=host.scrollHeight;
    const result=await api('/api/chats/'+encodeURIComponent(activeChatId)+'/messages',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message,study_id:form.study_id.value})});
    answer.textContent=result.answer||'\u0425\u0430\u0440\u0438\u0443 \u0438\u0440\u0441\u044d\u043d\u0433\u04af\u0439.';
    form.message.value='';host.scrollTop=host.scrollHeight;
  }catch(error){
    const assistant=answer||document.querySelector('#chat-messages .chat-message.assistant:last-child p');
    if(assistant)assistant.textContent=error.message;
    else fail({message:error.message});
  }finally{send.disabled=false;}
}
function copyAnswer(button){navigator.clipboard?.writeText(button.parentElement.querySelector('p').textContent).then(()=>fail({message:'Хариултыг хууллаа.'})).catch(()=>fail({message:'Хуулах боломжгүй байна.'}))}

async function aiExplain(id){const box=$('ai-explanation');if(!box)return;box.hidden=false;box.textContent='AI тайлбар бэлтгэж байна…';const form=new FormData();form.append('question','Энэ шинжилгээний бодит JSON илэрц, хэрэглэсэн загвар, хязгаарлалтыг Монгол хэлээр товч тайлбарла. Онош болон магадлал зохиохгүй.');try{const result=await api('/api/studies/'+encodeURIComponent(id)+'/genai',{method:'POST',body:form});box.innerHTML=`<strong>Хиймэл оюуны дэлгэрэнгүй тайлбар</strong><p>${esc(result.answer)}</p><small>Судалгааны туслах тайлбар</small>`}catch(e){box.textContent='AI тайлбарын хөдөлгүүртэй холбогдох боломжгүй байна. Сегментчиллийн үр дүнг харах боломжтой.'}}

function presentation(){document.body.classList.toggle('presentation');if(!document.fullscreenElement)document.documentElement.requestFullscreen?.().catch(()=>{});else document.exitFullscreen?.()}
document.documentElement.dataset.theme=localStorage.getItem('medseg-theme')||'light';
toggleTheme(document.documentElement.dataset.theme);
boot();

// Remove obsolete infrastructure copy that may remain in older cached pages.
const obsoleteCopyObserver = new MutationObserver(() => {
  document.querySelectorAll('body *').forEach(node => {
    if (node.children.length) return;
    if (/Орон\s+нутгийн\s+AI/i.test(node.textContent || '') ||
        /Орон\s+нутаг(?:ийн)?\s+AI/i.test(node.textContent || '')) {
      node.textContent = node.textContent
        .replace(/Орон\s+ну(?:тгийн|таг(?:ийн)?)[^?.]*AI[^?.]*[?.]?/gi, 'Зураг боловсруулалтын AI загварын явц.')
        .replace(/Орон\s+нутгийн\s+AI[^.\n]*\.?/gi, 'Зураг боловсруулалтын AI загварын явц.');
    }
  });
});
obsoleteCopyObserver.observe(document.body, {subtree:true, childList:true, characterData:true});

// Add a local preview and accessible keyboard behavior to the existing upload/chat
// screens without changing the inference/upload API contract.
const enhancedUiObserver = new MutationObserver(() => {
  enhanceScanViewer();
  const fileInput=document.querySelector('#file');
  if(fileInput && !fileInput.dataset.enhancedPreview){
    fileInput.dataset.enhancedPreview='1';
    const ensurePreview=()=>{
      let preview=document.querySelector('#upload-preview');
      if(!preview){
        preview=document.createElement('div');
        preview.id='upload-preview';
        preview.className='upload-preview';
        preview.setAttribute('aria-live','polite');
        fileInput.closest('.drop-zone')?.append(preview);
      }
      const file=fileInput.files?.[0];
      if(!file){preview.innerHTML='<span>Файл сонгоогүй</span>';return;}
      if(file.size>500*1024*1024){
        preview.innerHTML='<span class="upload-error">Файл 500 MB-аас хэтэрсэн байна.</span>';
        fileInput.value='';
        return;
      }
      if(file.type.startsWith('image/') || /\.(png|jpe?g|bmp|tif|tiff|webp)$/i.test(file.name)){
        preview.innerHTML=`<img src="${URL.createObjectURL(file)}" alt="Сонгосон зурагны урьдчилсан харагдац"><strong>${esc(file.name)}</strong><small>${(file.size/1048576).toFixed(2)} MB</small>`;
      }else{
        preview.innerHTML=`<strong>${esc(file.name)}</strong><small>${(file.size/1048576).toFixed(2)} MB</small>`;
      }
    };
    fileInput.addEventListener('change',ensurePreview);
  }
  const chatTextarea=document.querySelector('.chat-compose textarea');
  if(chatTextarea && !chatTextarea.dataset.enterEnhanced){
    chatTextarea.dataset.enterEnhanced='1';
    chatTextarea.addEventListener('keydown',e=>{
      if(e.key==='Enter' && !e.shiftKey){
        e.preventDefault();
        chatTextarea.closest('form')?.requestSubmit();
      }
    });
  }
});
enhancedUiObserver.observe(document.body,{subtree:true,childList:true});

function enhanceScanViewer(){
  const toolbar=document.querySelector('.scan-toolbar');
  const scan=document.querySelector('#scan');
  if(!toolbar || !scan)return;
  if(!toolbar.querySelector('.scan-mode-tabs')){
    const src=scan.getAttribute('src')||'';
    const match=src.match(/studies\/([^/]+)\/image\//);
    const id=match?decodeURIComponent(match[1]):'';
    const tabs=document.createElement('div');
    tabs.className='scan-mode-tabs';
    tabs.innerHTML=[
      ['original','Эх зураг'],['guide','Чиглүүлэгч маск'],['segmented','Сегментэй'],
      ['overlay','Давхарласан'],['lesion','Сегмент']
    ].map(([mode,label])=>`<button type="button" data-scan-mode="${mode}" class="${mode==='overlay'?'active':''}" onclick="setScanImage('${esc(id)}','${mode}')">${label}</button>`).join('');
    toolbar.insertBefore(tabs,toolbar.lastElementChild);
  }
  const controls=document.querySelector('.scan-controls');
  if(controls && !controls.querySelector('.viewer-reset')){
    const reset=document.createElement('button');
    reset.type='button';
    reset.className='viewer-reset';
    reset.textContent='Сэргээх';
    reset.onclick=()=>{zoom=1;bright=100;contrast=100;adjust()};
    controls.append(reset);
  }
  const src=scan.getAttribute('src')||'';
  const match=src.match(/studies\/([^/]+)\/image\//);
  if(match){
    const id=decodeURIComponent(match[1]);
    const legend=document.querySelector('#ct-organs');
    if(legend && legend.dataset.loaded!==id){
      legend.dataset.loaded=id;
      loadOrganLegend(id);
    }
  }
}

