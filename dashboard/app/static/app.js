'use strict';
const S={view:'overview',csrf:'',username:'admin',customers:[],jobs:[],documents:[],branding:null};
const $=s=>document.querySelector(s);
const idr=n=>'Rp'+new Intl.NumberFormat('id-ID').format(Number(n||0));
const nf=n=>new Intl.NumberFormat('id-ID').format(Number(n||0));
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ts=n=>n?new Date(Number(n)*1000).toLocaleDateString('id-ID',{day:'2-digit',month:'short',year:'numeric',timeZone:'Asia/Jakarta'}):'—';
const message=(txt,bad=false)=>{const box=document.createElement('div');box.className='toast'+(bad?' error':'');box.textContent=txt;$('#toasts').appendChild(box);setTimeout(()=>box.remove(),4300)};
const statusNames={baru:'Baru',dijadwalkan:'Dijadwalkan',proses:'Dalam proses',menunggu_sparepart:'Menunggu sparepart',selesai:'Selesai',dibatalkan:'Dibatalkan'};
const statusPill=v=>`<span class="pill ${esc(v)}">${esc(statusNames[v]||v)}</span>`;
async function api(path,method='GET',body){const o={method,credentials:'same-origin',headers:{}};if(body!==undefined){o.headers['Content-Type']='application/json';o.headers['X-CSRF-Token']=S.csrf;o.body=JSON.stringify(body)}const r=await fetch('/api'+path,o);if(r.status===401){location.href='/';throw Error('Sesi berakhir')};let data;try{data=await r.json()}catch{data={detail:'Respons server tidak valid'}};if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:'Permintaan gagal');return data}
const pageHeader=(eyebrow,title,desc,button='')=>`<div class="page-head"><div><div class="eyebrow">${eyebrow}</div><h1>${title}</h1><p>${desc}</p></div><div class="page-actions">${button}</div></div>`;
const empty=(text='Belum ada data yang dicatat.')=>`<div class="empty">${esc(text)}</div>`;
const table=(headers,rows)=>`<div class="panel"><div class="table-wrap"><table class="data-table"><thead><tr>${headers.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.join('')||`<tr><td colspan="${headers.length}">${empty()}</td></tr>`}</tbody></table></div></div>`;
const snapInfo=s=>s?.available?`Data TosBot disinkronkan ${Math.floor((s.age_seconds||0)/60)} menit lalu.`:'Belum ada sinkronisasi TosBot; data baru dashboard tetap bisa digunakan.';
const card=(name,value,ico,small)=>`<div class="kpi"><div class="kpi-top"><span>${name}</span><span class="kpi-icon">${ico}</span></div><div class="kpi-value">${value}</div><div class="kpi-bottom">${small}</div></div>`;
function barChart(rows){const max=Math.max(1,...rows.flatMap(x=>[x.income,x.expense]));return `<div class="chart">${rows.map(x=>`<div class="chart-col"><div class="chart-pair"><div title="Pemasukan ${idr(x.income)}" class="bar income" style="height:${Math.max(2,100*x.income/max)}%"></div><div title="Pengeluaran ${idr(x.expense)}" class="bar expense" style="height:${Math.max(2,100*x.expense/max)}%"></div></div><div class="chart-label">${esc(x.month)}</div></div>`).join('')}</div><div class="legend"><span>Pemasukan</span><span class="expense">Pengeluaran</span></div>`}
function meter(label,percent){const p=Number(percent||0);return `<div><div class="meter-row"><span>${label}</span><strong>${nf(p)}%</strong></div><div class="meter"><div class="meter-fill ${p>88?'high':''}" style="width:${Math.max(0,Math.min(100,p))}%"></div></div></div>`}
function businessOverview(d){
 const b=d.business;
 if(!b)return '<div class="source-note">Ringkasan bisnis belum tersedia. Segarkan halaman atau hubungi engineer.</div>';
 const warnings=[];
 if(b.untracked_count)warnings.push(nf(b.untracked_count)+' invoice belum diverifikasi');
 if(b.review_count)warnings.push(nf(b.review_count)+' invoice perlu diperiksa');
 if(b.missing_tracked_count)warnings.push(nf(b.missing_tracked_count)+' akun invoice tidak ditemukan di sumber aktif');
 if(!d.snapshot?.available)warnings.push('Snapshot Telegram belum tersedia');
 else if(d.snapshot.age_seconds>300)warnings.push('Snapshot Telegram lebih dari 5 menit');
 const note=warnings.length?'<div class="source-note"><b>Perhatian:</b> '+esc(warnings.join(' · '))+'. Nilai piutang dan pembayaran hanya mencakup invoice terverifikasi. <button class="linkish" data-view="documents">Periksa invoice →</button></div>':'';
 return '<div class="panel-h"><h2>Ringkasan bisnis</h2><button class="linkish" data-view="documents">Kelola invoice & penawaran →</button></div><div class="kpi-grid">'
 +card('Nilai penawaran aktif',idr(b.offer_total),'▤',nf(b.offer_count)+' penawaran aktif · bukan omzet')
 +card('Piutang terverifikasi',idr(b.outstanding),'◉',nf(b.tracked_count)+' invoice terverifikasi · seluruh periode')
 +card('Pembayaran terlacak',idr(b.paid),'✓','Termasuk saldo awal · bukan arus kas')
 +card('Piutang lewat jatuh tempo',idr(b.overdue),'◷','Bagian dari piutang terverifikasi')
 +'</div>'+note;
}
async function showOverview(){const [d,server]=await Promise.all([api('/overview'),api('/server')]);$('#view').innerHTML=pageHeader(esc(S.branding?.company_name||'TOSBOT OPERATIONS'),'Ringkasan operasional','Pantau aktivitas bisnis dan kondisi VPS dalam satu dashboard.',`<button class="btn-light" data-action="refresh">↻ Segarkan</button><button class="btn-primary" data-action="newjob">+ Order servis</button>`)+`<div class="kpi-grid">${card('Pelanggan aktif',nf(d.customers),'♙','Database pelanggan dashboard')}${card('Pekerjaan berjalan',nf(d.active_jobs),'▤','Belum selesai atau dibatalkan')}${card('Pekerjaan selesai',nf(d.completed_jobs),'✓','Total tercatat di dashboard')}${card('Nilai invoice aktif',idr(d.invoice_total),'▧',d.business?nf(d.business.invoice_count)+' invoice aktif · bukan kas':'Bukan jumlah piutang / saldo')}</div>${businessOverview(d)}<div class="panel-grid"><section class="panel"><div class="panel-h"><h2>Arus kas enam bulan</h2><small>Dashboard + data Telegram</small></div><div class="panel-body">${barChart(d.trend)}</div></section><section class="panel"><div class="panel-h"><h2>Kesehatan VPS</h2><button class="linkish" data-view="server">Detail sistem →</button></div><div class="panel-body"><div class="server-mini">${meter('Penggunaan CPU',server.cpu_percent)}${meter('Penggunaan RAM',server.ram_percent)}${meter('Penyimpanan utama',server.disk_percent)}</div><div class="meta-line"><span>Service TosBot</span><b>${esc(server.service)}</b></div></div></section></div><div class="panel-grid"><section class="panel"><div class="panel-h"><h2>Pekerjaan terbaru</h2><button class="linkish" data-view="jobs">Lihat semua →</button></div>${tableInner(['Pelanggan','Mesin','Teknisi','Status'],d.recent_jobs.map(r=>`<tr><td class="primary">${esc(r.customer)}</td><td>${esc(r.machine)}</td><td>${esc(r.technician||'—')}</td><td>${statusPill(r.status)}</td></tr>`))}</section><section class="panel"><div class="panel-h"><h2>Dokumen terbaru</h2><button class="linkish" data-view="documents">Lihat semua →</button></div><div class="panel-body listbox">${d.recent_documents.length?d.recent_documents.map(x=>`<div class="list-row"><div class="list-mark">${x.kind==='invoice'?'I':'P'}</div><div class="list-main"><b>${esc(x.customer)}</b><small>${esc(x.number)} · ${ts(x.created_at)}</small></div><div class="list-value">${idr(x.total)}</div></div>`).join(''):empty('Belum ada invoice/penawaran.')}</div></section></div><div class="source-note"><b>Sinkronisasi:</b> ${esc(snapInfo(d.snapshot))} Data TosBot disalin satu arah agar database produksi tidak diubah oleh web.</div><p class="footer-note">TosBot Dashboard · Ringkasan bisnis R10.1 · Zona waktu Asia/Jakarta · Modul pelanggan, servis, dan foto bisa dibaca langsung oleh chatbot ketika integrasi aktif.</p>`;
}
function tableInner(heads,rows){return `<div class="table-wrap"><table class="data-table"><thead><tr>${heads.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.join('')||`<tr><td colspan="${heads.length}">${empty()}</td></tr>`}</tbody></table></div>`}
async function showCustomers(){S.customers=await api('/customers');$('#view').innerHTML=pageHeader('DATA PERUSAHAAN','Pelanggan','Database pelanggan, PIC, dan informasi kontak.',`<button class="btn-primary" data-action="newcustomer">+ Tambah pelanggan</button>`)+table(['Nama pelanggan','PIC','Telepon','Email','Tindakan'],S.customers.map(c=>`<tr><td class="primary">${esc(c.name)}</td><td>${esc(c.pic||'—')}</td><td>${esc(c.phone||'—')}</td><td>${esc(c.email||'—')}</td><td><button class="mini-btn" data-action="editcustomer" data-id="${c.id}">Edit</button></td></tr>`))}
async function showJobs(){
 S.jobs=await api('/jobs');
 $('#view').innerHTML=pageHeader('WORK ORDER','Pekerjaan servis',
   'Kelola tiket, status, teknisi, serta foto asli barang/mesin yang akan diperbaiki.',
   `<button class="btn-primary" data-action="newjob">+ Buat pekerjaan</button>`)+
 table(['Order','Pelanggan','Mesin / Kerusakan','Teknisi','Jadwal','Estimasi','Foto barang','Status','Tindakan'],
  S.jobs.map(j=>`<tr><td class="primary">#${nf(j.id)}</td><td>${esc(j.customer)}</td><td>${esc(j.machine)}<div class="muted">${esc((j.problem||'').slice(0,70))}</div></td><td>${esc(j.technician||'—')}</td><td>${esc(j.scheduled_date||'—')}</td><td>${idr(j.estimate)}</td><td><button class="photo-open-btn" data-action="jobphotos" data-id="${j.id}" aria-label="Lihat dan unggah foto servis nomor ${j.id}">📷 ${nf(j.photo_count||0)} Foto</button></td><td><select data-status="${j.id}" aria-label="Ubah status pekerjaan ${j.id}">${Object.entries(statusNames).map(([v,label])=>`<option value="${v}" ${j.status===v?'selected':''}>${esc(label)}</option>`).join('')}</select></td><td><button class="mini-btn" data-edit-job="${j.id}">Edit</button></td></tr>`))+
 `<div class="source-note"><b>Foto barang:</b> klik tombol 📷 pada pekerjaan yang sesuai. Foto tersimpan per nomor tiket, sehingga TosBot Telegram akan mengirim foto tiket yang benar saat Anda meminta "foto servis #2".</div>`;
 document.querySelectorAll('[data-edit-job]').forEach(b=>b.onclick=()=>jobModal(Number(b.dataset.editJob)).catch(e=>message(e.message,true)));
}

const receivableState={q:'',status:'all',offset:0,limit:50,rows:[]};
let showTrash=false;
const arLabels={untracked:'Belum diverifikasi',unpaid:'Belum lunas',partial:'Sebagian dibayar',paid:'Lunas',review:'Perlu diperiksa'};
const requestKey=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
const docKey=d=>d.source+':'+d.id;
async function showDocuments(){
 const [docs,profile,ar,trash]=await Promise.all([api('/documents'),api('/document-settings'),api('/receivables?'+new URLSearchParams({q:receivableState.q,status:receivableState.status,limit:receivableState.limit,offset:receivableState.offset})),api('/documents/trash')]);
 S.documents=docs;receivableState.rows=ar.rows;
 const warning=profile.missing.length?' <div class="source-note">Profil PDF belum lengkap: '+profile.missing.map(esc).join(', ')+'</div>':'';
 const snapshot=esc(snapInfo(ar.snapshot));
 $('#view').innerHTML=pageHeader('ADMINISTRASI BISNIS','Penawaran, invoice & piutang','Pantau dokumen, pembayaran, dan sisa tagihan.', '<button class="btn-primary" data-action="newdocument">+ Buat dokumen</button> <button class="btn-light" id="toggle-trash">Tempat sampah ('+nf(trash.length)+')</button>')+warning
 +'<div class="totals-row"><div class="total-chip"><small>Piutang terverifikasi (hasil filter)</small><strong>'+idr(ar.outstanding)+'</strong></div><div class="total-chip"><small>Lewat jatuh tempo</small><strong>'+idr(ar.overdue)+'</strong></div><div class="total-chip"><small>Sudah dibayar (terlacak)</small><strong>'+idr(ar.paid)+'</strong></div><div class="total-chip"><small>Invoice belum diverifikasi</small><strong>'+nf(ar.unknown_matching_query)+'</strong></div></div>'
 +'<div class="source-note">'+snapshot+' Invoice lama tidak otomatis dianggap belum lunas. '+(ar.missing_tracked_count?'PERINGATAN: '+nf(ar.missing_tracked_count)+' invoice terlacak tidak ditemukan dalam sumber saat ini. ':'')+(ar.review_count?'Periksa '+nf(ar.review_count)+' invoice dengan identitas berubah.':'')+'</div>'
 +'<div class="panel"><div class="panel-h"><h2>Piutang invoice</h2></div><div class="panel-body"><details><summary>Panduan status invoice</summary><p><b>Belum diverifikasi:</b> riwayat pembayaran belum diketahui. <b>Belum lunas:</b> belum dibayar. <b>Sebagian dibayar:</b> ada sisa tagihan. <b>Lunas:</b> sisa nol. <b>Perlu diperiksa:</b> sumber atau pembayaran tidak konsisten. <b>Semua belum lunas:</b> gabungan belum lunas dan sebagian. <b>Lewat jatuh tempo:</b> masih ada sisa dan tanggal jatuh tempo terlewati.</p></details><form id="ar-filter"><div class="form-grid"><div class="field"><label for="ar-q">Pelanggan / nomor invoice</label><input id="ar-q" name="q" maxlength="200" value="'+esc(receivableState.q)+'"></div><div class="field"><label for="ar-status">Status</label><select id="ar-status" name="status">'+Object.entries({all:'Semua',...arLabels,outstanding:'Semua belum lunas',overdue:'Lewat jatuh tempo'}).map(([v,l])=>'<option value="'+v+'" '+(v===receivableState.status?'selected':'')+'>'+esc(l)+'</option>').join('')+'</select></div></div><div class="page-actions"><button class="btn-primary" type="submit">Terapkan</button></div></form></div></div>'
 +table(['Invoice','Pelanggan','Nilai','Dibayar','Sisa','Jatuh tempo','Status','Tindakan'],ar.rows.map(d=>'<tr><td class="primary">'+esc(d.number)+'<div class="muted">'+esc(d.source)+'</div></td><td>'+esc(d.customer)+'</td><td>'+idr(d.total)+'</td><td>'+(d.paid===null?'—':idr(d.paid))+'</td><td>'+(d.remaining===null?'—':idr(d.remaining))+'</td><td>'+esc(d.due_date||'—')+'</td><td>'+esc(arLabels[d.status])+(d.overdue?' · Terlambat':'')+'</td><td>'+(d.status==='untracked'?'<button class="mini-btn" data-track="'+docKey(d)+'">Verifikasi saldo</button>':d.status==='review'?(esc(d.review_reason||'Periksa sumber')+(d.account_id?' <button class="mini-btn" data-history="'+docKey(d)+'">Histori</button>':'')):(d.remaining>0?'<button class="mini-btn" data-pay="'+docKey(d)+'">Catat pembayaran</button> ':'')+'<button class="mini-btn" data-history="'+docKey(d)+'">Histori</button>')+' <button class="mini-btn" data-archive="'+docKey(d)+'">Hapus</button></td></tr>'))
 +'<div class="page-actions"><small>'+nf(ar.count)+' invoice cocok</small><button class="btn-light" id="ar-prev" '+(ar.offset===0?'disabled':'')+'>Sebelumnya</button><button class="btn-light" id="ar-next" '+(ar.offset+ar.rows.length>=ar.count?'disabled':'')+'>Berikutnya</button></div>'
 +'<div class="panel-h"><h2>Semua dokumen</h2></div>'+table(['Nomor','Pelanggan','Jenis','Tanggal','Nilai','Sumber','PDF / Tindakan'],docs.map(d=>'<tr><td class="primary">'+esc(d.number)+'</td><td>'+esc(d.customer)+'</td><td>'+(d.kind==='invoice'?'Invoice':'Penawaran')+'</td><td>'+ts(d.created_at)+'</td><td>'+idr(d.total)+'</td><td><span class="badge-source">'+esc(d.source)+'</span></td><td><a class="mini-btn" href="'+esc(d.download)+'" download>Unduh PDF</a> '+(d.kind==='offer'&&d.source==='dashboard'?(d.converted_invoice_id?'Sudah dibuat invoice':'<button class="mini-btn" data-convert="'+d.id+'">Buat invoice</button>'):'')+' <button class="mini-btn" data-archive="'+docKey(d)+'">Hapus</button></td></tr>'))
 +(showTrash?'<div class="panel-h"><h2>Tempat sampah</h2></div><div class="source-note">Dokumen di sini tidak dihitung dalam statistik aktif atau piutang. PDF asli tetap disimpan.</div>'+table(['Nomor','Pelanggan','Nilai','Alasan','Dihapus','Tindakan'],trash.map(d=>'<tr><td>'+esc(d.number)+'<div class="muted">'+esc(d.source)+'</div></td><td>'+esc(d.customer)+'</td><td>'+idr(d.total)+'</td><td>'+esc(d.reason)+'</td><td>'+ts(d.archived_at)+'</td><td>'+(d.available?'<a class="mini-btn" href="'+esc(d.download)+'" download>PDF</a> <button class="mini-btn" data-restore="'+trash.indexOf(d)+'">Pulihkan</button>':'Sumber tidak tersedia')+'</td></tr>')):'');
 $('#toggle-trash').onclick=()=>{showTrash=!showTrash;showDocuments().catch(e=>message(e.message,true))};
 document.querySelectorAll('[data-archive]').forEach(b=>b.onclick=()=>archiveModal(docs.find(d=>docKey(d)===b.dataset.archive)));
 document.querySelectorAll('[data-restore]').forEach(b=>b.onclick=()=>restoreModal(trash[Number(b.dataset.restore)]));
 $('#ar-filter').onsubmit=e=>{e.preventDefault();const data=Object.fromEntries(new FormData(e.currentTarget));Object.assign(receivableState,data,{offset:0});showDocuments().catch(e=>message(e.message,true))};
 $('#ar-prev').onclick=()=>{receivableState.offset=Math.max(0,ar.offset-ar.limit);showDocuments().catch(e=>message(e.message,true))};
 $('#ar-next').onclick=()=>{receivableState.offset=ar.offset+ar.limit;showDocuments().catch(e=>message(e.message,true))};
 const bind=(key,fn)=>document.querySelectorAll('[data-'+key+']').forEach(b=>b.onclick=()=>Promise.resolve().then(()=>fn(receivableState.rows.find(d=>docKey(d)===b.dataset[key]))).catch(e=>message(e.message,true)));
 bind('track',trackModal);bind('pay',paymentModal);bind('history',paymentHistory);
 document.querySelectorAll('[data-convert]').forEach(b=>b.onclick=()=>conversionModal(Number(b.dataset.convert)).catch(e=>message(e.message,true)));
}
function archiveModal(d){
 if(!d){message('Dokumen tidak ditemukan, segarkan halaman.',true);return}
 modal('Hapus dokumen','<p><b>'+esc(d.number)+'</b> · '+esc(d.customer)+' · '+idr(d.total)+'</p><p>Dokumen akan dipindahkan ke tempat sampah dan tidak dihitung dalam statistik maupun piutang aktif. PDF dan transaksi keuangan tetap disimpan. Invoice dengan pembayaran aktif atau saldo awal dibayar tidak dapat dihapus langsung.</p>'+field('reason','Alasan','Dokumen percobaan'),async f=>{
  await api('/documents/'+d.source+'/'+d.id+'/archive','POST',{number:d.number,kind:d.kind,created_at:d.created_at,customer:d.customer,total:d.total,reason:String(f.get('reason')||'')});
  receivableState.offset=0;
 });
 $('#modal-form button[type=submit]').textContent='Hapus dokumen';
}
function restoreModal(d){
 modal('Pulihkan dokumen','<p>'+esc(d.number)+' · '+esc(d.customer)+'</p><p>Dokumen akan kembali ke daftar aktif dan perhitungan bisnis.</p>',async()=>{
  await api('/documents/'+d.source+'/'+d.id+'/restore','POST',{number:d.number,kind:d.kind,created_at:d.created_at});
 });
 $('#modal-form button[type=submit]').textContent='Pulihkan';
}
function trackModal(d){
 modal('Verifikasi saldo invoice', '<p>'+esc(d.number)+' · '+esc(d.customer)+' · '+idr(d.total)+'</p><p>Masukkan total pembayaran yang benar-benar sudah diterima sebelum mulai pelacakan. Ini hanya saldo awal, bukan pemasukan baru.</p><div class="form-grid">'+field('opening_paid','Sudah dibayar (Rp)','','number')+field('due_date','Jatuh tempo (opsional)','','date')+'</div>',async f=>{
  const o=Object.fromEntries(f);if(o.opening_paid==='')throw Error('Isi pembayaran awal, termasuk 0 jika belum dibayar.');o.opening_paid=Number(o.opening_paid);if(!Number.isSafeInteger(o.opening_paid)||o.opening_paid<0||o.opening_paid>d.total)throw Error('Nominal tidak valid.');
  await api('/receivables/'+d.source+'/'+d.id+'/track','POST',o);
 });
}
async function paymentModal(d){
 const requestId=requestKey();
 let rows=[],offset=0,sequence=0,loading=false,filters={};
 modal('Catat pembayaran invoice','<p>'+esc(d.number)+' · '+esc(d.customer)+'</p><p>Sisa tagihan: <b>'+idr(d.remaining)+'</b></p><div class="form-grid">'+field('mode','Apakah pembayaran sudah tercatat?','','select',true,'<option value="">Pilih sumber pembayaran</option><option value="new">Belum, catat pemasukan baru</option><option value="existing">Sudah, hubungkan pemasukan lama</option>')+'</div><div id="receipt-search" hidden><div class="form-grid"><label>Keterangan / kategori<input id="receipt-q" maxlength="200"></label><label>Mulai tanggal<input id="receipt-start" type="date"></label><label>Sampai tanggal<input id="receipt-end" type="date"></label><label>Nominal persis (opsional)<input id="receipt-amount" type="number" min="1" step="1"></label><label>Sumber<select id="receipt-source"><option value="">Semua</option><option value="dashboard">Dashboard</option><option value="telegram">Telegram</option></select></label></div><div class="page-actions"><button type="button" class="btn-light" id="receipt-find">Cari pemasukan</button></div>'+field('existing','Pilih pemasukan','','select',true,'<option value="">Pilih hasil pencarian</option>')+'<div class="page-actions"><small id="receipt-count"></small><button type="button" class="btn-light" id="receipt-prev" disabled>Sebelumnya</button><button type="button" class="btn-light" id="receipt-next" disabled>Berikutnya</button></div><div class="source-note" id="receipt-status"></div></div><div class="form-grid">'+field('amount','Nominal (Rp)',d.remaining,'number')+field('date','Tanggal pembayaran',jakartaDate(Date.now()/1000),'date')+field('note','Catatan','','textarea',true)+'</div><p>Jangan hubungkan pemasukan yang sudah dihitung dalam saldo awal invoice. Pilihan yang sudah terkait invoice lain atau dibatalkan tidak ditampilkan.</p>',async f=>{
  const o=Object.fromEntries(f);o.amount=Number(o.amount);o.request_id=requestId;
  if(!['new','existing'].includes(o.mode))throw Error('Pilih sumber pembayaran.');
  if(!Number.isSafeInteger(o.amount)||o.amount<=0||!o.date)throw Error('Nominal dan tanggal wajib valid.');
  if(o.mode==='existing'){
   if(loading)throw Error('Pencarian sedang berlangsung.');
   const x=rows.find(r=>docKey(r)===o.existing);
   if(!x)throw Error('Pilih pemasukan dari hasil pencarian.');
   o.existing_source=x.source;o.existing_id=x.id;o.amount=x.amount;o.date=jakartaDate(x.ts);
  }
  delete o.mode;delete o.existing;await api('/receivables/'+d.source+'/'+d.id+'/payments','POST',o);
 });
 const mode=$('#field-mode'),select=$('#field-existing'),amount=$('#field-amount'),date=$('#field-date'),panel=$('#receipt-search'),prev=$('#receipt-prev'),next=$('#receipt-next'),status=$('#receipt-status'),count=$('#receipt-count');
 const clear=()=>{rows=[];select.innerHTML='<option value="">Pilih hasil pencarian</option>';prev.disabled=true;next.disabled=true;count.textContent='';amount.value='';date.value=''};
 async function search(page=0,refresh=false){
  if(mode.value!=='existing')return;
  const ticket=++sequence;clear();loading=true;status.textContent='Mencari pemasukan...';
  try{
   if(refresh){
    filters={q:$('#receipt-q').value,start_date:$('#receipt-start').value,end_date:$('#receipt-end').value,income_source:$('#receipt-source').value};
    const raw=$('#receipt-amount').value;if(raw){if(!Number.isSafeInteger(Number(raw))||Number(raw)<=0)throw Error('Nominal pencarian harus rupiah bulat.');filters.amount=raw}
   }
   const params=new URLSearchParams({...filters,offset:page,limit:30});
   const result=await api('/receivables/'+d.source+'/'+d.id+'/available-income?'+params);
   if(ticket!==sequence||!mode.isConnected||!$('#modal').open)return;
   rows=result.rows;offset=result.offset;
   select.innerHTML='<option value="">Pilih hasil pencarian</option>'+rows.map(r=>'<option value="'+esc(docKey(r))+'">'+esc(jakartaDate(r.ts)+' | '+idr(r.amount)+' | '+r.note+' | '+r.source)+'</option>').join('');
   count.textContent=nf(result.count)+' pemasukan cocok';
   prev.disabled=offset===0;next.disabled=offset+rows.length>=result.count;
   status.textContent=snapInfo(result.snapshot)+(rows.length?'':' Tidak ada pemasukan cocok. Ubah filter; jangan catat ulang jika belum yakin.');
  }catch(e){if(ticket===sequence&&mode.isConnected){status.textContent=e.message;message(e.message,true)}}
  finally{if(ticket===sequence)loading=false}
 }
 mode.onchange=()=>{sequence++;loading=false;clear();const existing=mode.value==='existing';panel.hidden=!existing;amount.readOnly=existing;date.readOnly=existing;
  if(existing)search(0,true);else{amount.value=d.remaining;date.value=jakartaDate(Date.now()/1000)}};
 select.onchange=()=>{const r=rows.find(x=>docKey(x)===select.value);amount.value=r?r.amount:'';date.value=r?jakartaDate(r.ts):''};
 $('#receipt-find').onclick=()=>search(0,true);
 prev.onclick=()=>search(Math.max(0,offset-30));next.onclick=()=>search(offset+30);
}

async function paymentHistory(d){
 const h=await api('/receivables/'+d.source+'/'+d.id+'/payments');
 $('#modal-content').innerHTML='<div class="modal-head"><h2>Histori pembayaran</h2><button class="close-btn" id="close-dialog">×</button></div><div class="modal-content"><p>'+esc(d.number)+' · Saldo awal dibayar: '+idr(h.opening_paid)+'</p>'+table(['Tanggal','Nominal','Sumber','Status','Tindakan'],h.payments.map(r=>'<tr><td>'+ts(r.ts)+'</td><td>'+idr(r.amount)+'</td><td>'+esc(r.finance_source)+(r.new_cash?' (baru)':' (dikaitkan)')+'</td><td>'+esc(r.voided_at?'Dibatalkan: '+r.void_reason:'Aktif')+'</td><td>'+(r.voided_at?'—':'<button class="mini-btn" data-void-payment="'+r.id+'">Koreksi / batal</button>')+'</td></tr>'))+'</div>';
 $('#modal').showModal();$('#close-dialog').onclick=()=>$('#modal').close();
 document.querySelectorAll('[data-void-payment]').forEach(b=>b.onclick=()=>{const r=h.payments.find(x=>x.id===Number(b.dataset.voidPayment));$('#modal').close();modal('Batalkan pembayaran','<p>'+idr(r.amount)+' · '+(r.new_cash?'Pemasukan yang dibuat oleh pembayaran ini juga akan dikeluarkan dari laporan keuangan.':'Pemasukan asli tetap tercatat; hanya hubungan ke invoice dibatalkan.')+'</p>'+field('reason','Alasan pembatalan','','textarea',true),async f=>{await api('/receivables/payments/'+r.id+'/void','POST',Object.fromEntries(f))})});
}
async function conversionModal(id){
 const d=await api('/documents/web/'+id+'/conversion-preview');
 modal('Buat invoice dari penawaran','<p>'+esc(d.number)+' · '+esc(d.customer)+'</p>'+table(['Barang / jasa','Jumlah','Harga'],d.items.map(r=>'<tr><td>'+esc(r.name)+'</td><td>'+nf(r.qty)+' '+esc(r.unit)+'</td><td>'+idr(r.price)+'</td></tr>'))+'<p>Diskon: '+idr(d.discount)+' · <b>Total: '+idr(d.total)+'</b></p><div class="form-grid">'+field('po_number','Nomor PO (opsional)')+field('payment_type','Metode pembayaran','Transfer')+field('due_date','Jatuh tempo (opsional)','','date')+'</div><p>Rincian asli disalin tanpa perubahan. Simpan untuk menerbitkan satu invoice baru.</p>',async f=>{const result=await api('/documents/web/'+id+'/convert','POST',Object.fromEntries(f));message('Invoice '+result.number+' tersedia')});
}

const financeState={filters:{},offset:0,request:0,limit:100,rows:[]};
const jakartaDate=seconds=>{const p=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Jakarta',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(seconds*1000)).map(x=>[x.type,x.value]));return p.year+'-'+p.month+'-'+p.day};
function financeParams(extra={}){return new URLSearchParams({...financeState.filters,...extra}).toString()}
async function financeDownload(fmt){
 const r=await fetch('/api/finance/export/'+fmt+'?'+financeParams(),{credentials:'same-origin'});
 if(r.status===401){location.href='/';return}
 if(!r.ok){let d=await r.json().catch(()=>({}));throw Error(d.detail||'Ekspor gagal')}
 const url=URL.createObjectURL(await r.blob()),a=document.createElement('a');
 a.href=url;a.download='laporan-keuangan.'+fmt;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
async function showFinance(){
 const seq=++financeState.request, f=financeState.filters;
 const d=await api('/finance/report?'+financeParams({limit:financeState.limit,offset:financeState.offset}));
 if(S.view!=='finance'||seq!==financeState.request)return;
 financeState.rows=d.rows;
 if(financeState.offset>=d.count&&financeState.offset>0){financeState.offset=0;return showFinance()}
 const opt=(v,label,k)=>'<option value="'+v+'" '+((f[k]||'')===v?'selected':'')+'>'+label+'</option>';
 $('#view').innerHTML=pageHeader('LAPORAN KEUANGAN','Keuangan','Pencatatan pemasukan dan pengeluaran, termasuk salinan dari Telegram.',`<button class="btn-light" id="finance-xlsx">Unduh Excel</button><button class="btn-light" id="finance-pdf">Unduh PDF</button><button class="btn-primary" data-action="newmoney">+ Catat transaksi</button>`)
 +`<div class="panel"><div class="panel-body"><form id="finance-filter"><div class="form-grid">
 <label>Periode cepat<select name="scope">${opt('','Semua / rentang tanggal','scope')}${opt('today','Hari ini','scope')}${opt('month','Bulan ini','scope')}</select></label>
 <label>Bulan dan tahun<input type="month" name="month" value="${esc(/^\d{4}-\d{2}$/.test(f.scope||'')?f.scope:'')}"></label>
 <label>Dari tanggal<input type="date" name="start_date" value="${esc(f.start_date||'')}"></label>
 <label>Sampai tanggal<input type="date" name="end_date" value="${esc(f.end_date||'')}"></label>
 <label>Jenis<select name="kind">${opt('','Semua jenis','kind')}${opt('income','Pemasukan','kind')}${opt('expense','Pengeluaran','kind')}</select></label>
 <label>Sumber<select name="source">${opt('','Semua sumber','source')}${opt('telegram','Telegram','source')}${opt('dashboard','Dashboard','source')}</select></label>
 <label>Kategori (persis)<input name="category" maxlength="120" value="${esc(f.category||'')}" placeholder="Contoh: transportasi"></label>
 <label>Cari keterangan / kategori<input name="q" maxlength="200" value="${esc(f.q||'')}" placeholder="Contoh: Jack A4S"></label>
 </div><div class="page-actions"><button class="btn-primary" type="submit">Terapkan filter</button><button class="btn-light" type="button" id="finance-reset">Reset filter</button></div></form></div></div>
 <div class="totals-row"><div class="total-chip"><small>Total pemasukan (hasil filter)</small><strong>${idr(d.income)}</strong></div><div class="total-chip"><small>Total pengeluaran (hasil filter)</small><strong>${idr(d.expense)}</strong></div><div class="total-chip"><small>Selisih arus kas</small><strong>${idr(d.difference)}</strong></div><div class="total-chip"><small>Transaksi</small><strong>${nf(d.count)}</strong></div></div>
 <div class="source-note">Total dan ekspor mencakup seluruh hasil filter, bukan hanya halaman ini. ${esc(f.source==='dashboard'?'Hanya sumber Dashboard.':snapInfo(d.snapshot))} ${d.snapshot?.available&&d.snapshot.age_seconds>300&&f.source!=='dashboard'?'PERINGATAN: snapshot lebih dari 5 menit.':''} Bukan saldo rekening.</div>`
 +table(['Tanggal','Jenis','Kategori','Keterangan','Nilai','Sumber','Tindakan'],d.rows.map(r=>`<tr><td>${ts(r.ts)}</td><td>${r.kind==='income'?'Pemasukan':'Pengeluaran'}</td><td class="primary">${esc(r.category)}</td><td>${esc(r.note)}</td><td class="primary">${idr(r.amount)}</td><td><span class="badge-source">${r.source==='telegram'?'Telegram':'Dashboard'}</span></td><td>${r.source==='dashboard'?(r.invoice_linked?'Terkait invoice':`<button class="mini-btn" data-edit-money="${r.id}">Koreksi</button>`):'Read-only'}</td></tr>`))
 +`<div class="page-actions"><small>${d.count?nf(d.offset+1):'0'}–${nf(Math.min(d.offset+d.rows.length,d.count))} dari ${nf(d.count)}</small><button class="btn-light" id="finance-prev" ${d.offset===0?'disabled':''}>Sebelumnya</button><button class="btn-light" id="finance-next" ${d.offset+d.rows.length>=d.count?'disabled':''}>Berikutnya</button></div>`;
 document.querySelectorAll('[data-edit-money]').forEach(b=>b.onclick=()=>{const row=financeState.rows.find(r=>r.source==='dashboard'&&r.id===Number(b.dataset.editMoney));if(row)moneyModal(row)});
 const form=$('#finance-filter'), select=form.elements.scope, month=form.elements.month, start=form.elements.start_date,end=form.elements.end_date;
 select.onchange=()=>{if(select.value){month.value='';start.value='';end.value=''}};
 month.onchange=()=>{if(month.value){select.value='';start.value='';end.value=''}};
 start.onchange=end.onchange=()=>{if(start.value||end.value){select.value='';month.value=''}};
 form.onsubmit=async e=>{e.preventDefault();const next=Object.fromEntries(new FormData(form));
  if(next.start_date&&next.end_date&&next.start_date>next.end_date){message('Tanggal awal melebihi tanggal akhir',true);return}
  next.scope=next.month||next.scope||'all';delete next.month;
  if(next.scope!=='all'){next.start_date='';next.end_date=''}
  financeState.filters=Object.fromEntries(Object.entries(next).filter(([,v])=>v&&v!=='all'));financeState.offset=0;
  try{await showFinance()}catch(err){message(err.message,true)}
 };
 $('#finance-reset').onclick=()=>{financeState.filters={};financeState.offset=0;showFinance().catch(e=>message(e.message,true))};
 $('#finance-prev').onclick=()=>{financeState.offset=Math.max(0,d.offset-d.limit);showFinance().catch(e=>message(e.message,true))};
 $('#finance-next').onclick=()=>{financeState.offset=d.offset+d.limit;showFinance().catch(e=>message(e.message,true))};
 for(const fmt of ['xlsx','pdf'])$('#finance-'+fmt).onclick=async e=>{const b=e.currentTarget;b.disabled=true;try{await financeDownload(fmt)}catch(err){message(err.message,true)}finally{b.disabled=false}};
}
async function showReminders(){const r=await api('/reminders');$('#view').innerHTML=pageHeader('AGENDA','Pengingat TosBot','Salinan pengingat yang dicatat melalui Telegram.',`<button class="btn-light" data-action="refresh">↻ Segarkan</button>`)+`<div class="source-note">Pengingat saat ini read-only dari Telegram. Tambah atau ubah jadwal melalui TosBot agar tidak terjadi duplikasi notifikasi.</div>`+table(['ID','Pengingat','Jadwal','Status'],r.map(x=>`<tr><td>#${x.id}</td><td class="primary">${esc(x.title)}</td><td>${ts(x.due)}</td><td>${esc(x.state)}</td></tr>`))}
async function showServer(){const s=await api('/server');const gb=n=>(Number(n)/1073741824).toFixed(2)+' GB';$('#view').innerHTML=pageHeader('SERVER MONITORING','Kondisi VPS','Statistik sistem saat ini (read-only).',`<button class="btn-light" data-action="refresh">↻ Segarkan</button>`)+`<div class="system-grid"><div class="metric-card"><small>CPU terpakai</small><b>${nf(s.cpu_percent)}%</b>${meter('CPU',s.cpu_percent)}</div><div class="metric-card"><small>RAM terpakai</small><b>${gb(s.ram_used)}</b><p>Dari ${gb(s.ram_total)}</p>${meter('RAM',s.ram_percent)}</div><div class="metric-card"><small>Disk terpakai</small><b>${gb(s.disk_used)}</b><p>Dari ${gb(s.disk_total)}</p>${meter('Disk',s.disk_percent)}</div></div><div class="panel"><div class="panel-h"><h2>Informasi layanan</h2></div><div class="panel-body"><div class="list-row"><div class="list-main"><b>Hostname</b></div><div class="list-value">${esc(s.hostname)}</div></div><div class="list-row"><div class="list-main"><b>Service tosbot-ai</b></div><div class="list-value">${esc(s.service)}</div></div><div class="list-row"><div class="list-main"><b>Uptime server</b></div><div class="list-value">${nf(Math.floor(s.uptime_seconds/86400))} hari</div></div><div class="list-row"><div class="list-main"><b>Sinkronisasi data Telegram</b></div><div class="list-value">${s.snapshot.available?Math.floor(s.snapshot.age_seconds/60)+' menit lalu':'Belum tersedia'}</div></div></div></div><div class="source-note">Panel web tidak mengeksekusi perintah root Linux. Operasi administrator tetap dipisahkan dari dashboard demi keamanan.</div>`}

function modal(title,body,onSave){$('#modal-content').innerHTML=`<div class="modal-head"><h2>${title}</h2><button type="button" class="close-btn" id="close-dialog">×</button></div><form id="modal-form"><div class="modal-content">${body}<div class="modal-actions"><button class="btn-light" type="button" id="cancel-dialog">Batal</button><button class="btn-primary" type="submit">Simpan</button></div></div></form>`;$('#modal').showModal();$('#close-dialog').onclick=$('#cancel-dialog').onclick=()=>$('#modal').close();$('#modal-form').onsubmit=async ev=>{ev.preventDefault();const btn=$('#modal-form button[type=submit]');btn.disabled=true;try{if(await onSave(new FormData(ev.currentTarget))===false)return;$('#modal').close();message('Data berhasil disimpan');navigate(S.view)}catch(e){message(e.message,true)}finally{btn.disabled=false}}}
function field(name,label,value='',type='text',full=false,opts=''){return `<div class="field ${full?'full':''}"><label for="field-${name}">${label}</label>${type==='textarea'?`<textarea id="field-${name}" name="${name}">${esc(value)}</textarea>`:type==='select'?`<select id="field-${name}" name="${name}">${opts}</select>`:`<input id="field-${name}" name="${name}" type="${type}" value="${esc(value)}" ${name==='name'?'required':''}>`}</div>`}
function customerModal(cid){const c=S.customers.find(x=>x.id===cid)||{};const body=`<div class="form-grid">${field('name','Nama perusahaan / pelanggan',c.name||'','text',true)}${field('pic','Nama PIC',c.pic)}${field('phone','Telepon / WhatsApp',c.phone)}${field('email','Email',c.email,'email')}${field('address','Alamat workshop / kantor',c.address,'textarea',true)}${field('note','Catatan tambahan',c.note,'textarea',true)}</div>`;modal(cid?'Edit pelanggan':'Tambah pelanggan',body,async f=>{const obj=Object.fromEntries(f);await api(cid?`/customers/${cid}`:'/customers',cid?'PUT':'POST',obj)})}
async function jobModal(jid=null){
 if(!S.customers.length)S.customers=await api('/customers');
 if(!S.customers.length){message('Tambahkan pelanggan terlebih dahulu.',true);navigate('customers');return}
 const j=S.jobs.find(x=>x.id===jid)||{};
 const opts=S.customers.map(x=>`<option value="${x.id}" ${x.id===j.customer_id?'selected':''}>${esc(x.name)}</option>`).join('');
 const statusOpts=Object.entries(statusNames).map(([v,n])=>`<option value="${v}" ${v===j.status?'selected':''}>${esc(n)}</option>`).join('');
 modal(jid?'Edit pekerjaan servis':'Pekerjaan servis baru',`<div class="form-grid">${field('customer_id','Pelanggan','','select',true,opts)}${field('machine','Jenis / model mesin',j.machine||'')}${field('technician','Teknisi',j.technician||'')}${field('scheduled_date','Tanggal kunjungan',j.scheduled_date||'','date')}${field('estimate','Estimasi biaya (Rp)',j.estimate||0,'number')}${field('status','Status','','select',false,statusOpts)}${field('problem','Keluhan mesin',j.problem||'','textarea',true)}${field('notes','Catatan teknisi',j.notes||'','textarea',true)}</div>`,async f=>{
 const o=Object.fromEntries(f);o.customer_id=Number(o.customer_id);o.estimate=Number(o.estimate||0);await api(jid?'/jobs/'+jid:'/jobs',jid?'PUT':'POST',o)
 });
}
function moneyModal(row=null){
 const r=row||{}, requestId=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
 const options=['income','expense'].map(v=>'<option value="'+v+'" '+(r.kind===v?'selected':'')+'>'+(v==='income'?'Pemasukan':'Pengeluaran')+'</option>').join('');
 modal(row?'Koreksi transaksi Dashboard':'Catat transaksi keuangan',`<div class="form-grid">${field('kind','Jenis','','select',false,options)}${field('amount','Jumlah (Rp)',r.amount||'','number')}${field('date','Tanggal transaksi',jakartaDate(row?r.ts:Date.now()/1000),'date')}${field('category','Kategori',r.category||'','text',true)}${field('note','Keterangan',r.note||'','textarea',true)}${row?field('reason','Alasan koreksi','','textarea',true):''}</div>`,async f=>{
  const o=Object.fromEntries(f);o.amount=Number(o.amount);
  if(!o.date)throw Error('Isi tanggal transaksi.');
  if(!Number.isSafeInteger(o.amount)||o.amount<=0)throw Error('Nominal harus bilangan rupiah positif.');
  if(row){o.expected={kind:r.kind,amount:r.amount,category:r.category,note:r.note,ts:r.ts};await api('/finance/'+r.id,'PUT',o)}
  else{o.request_id=requestId;await api('/finance','POST',o)}
 });
}
function addDocRow(){const el=document.createElement('div');el.className='doc-row';el.innerHTML='<input name="item_name" placeholder="Nama barang / jasa" required maxlength="180"><input name="qty" type="number" min="1" value="1" required><input name="unit" value="UNIT" maxlength="12"><input name="price" type="number" min="0" placeholder="Harga" required><input name="note" placeholder="Keterangan item" maxlength="400"><button type="button" title="Hapus item" class="remove-doc-row">×</button>';$('#doc-items').append(el);el.querySelector('.remove-doc-row').onclick=()=>el.remove()}
function documentModal(){modal('Buat penawaran / invoice',`<div class="form-grid">${field('kind','Jenis dokumen','','select',false,'<option value="offer">Penawaran</option><option value="invoice">Invoice</option>')}${field('customer','Nama perusahaan / pelanggan','','text')}${field('attention','Kepada PIC','','text',true)}${field('po_number','Nomor PO (invoice)')}${field('payment_type','Metode pembayaran','Transfer')}${field('due_date','Jatuh tempo invoice (opsional)','','date')}${field('discount','Diskon nominal (Rp)',0,'number')}${field('terms','Ketentuan penawaran','','textarea',true)}</div><div class="field"><label>Rincian barang / jasa</label><div id="doc-items" class="doc-items"></div><button type="button" class="btn-light" id="add-doc-item">+ Tambah item</button></div>`,async f=>{const rows=[...$('#doc-items').querySelectorAll('.doc-row')].map(r=>({name:r.querySelector('[name=item_name]').value,qty:Number(r.querySelector('[name=qty]').value),unit:r.querySelector('[name=unit]').value,price:Number(r.querySelector('[name=price]').value),note:r.querySelector('[name=note]').value}));const o=Object.fromEntries(f);o.discount=Number(o.discount||0);o.items=rows;const subtotal=rows.reduce((sum,x)=>sum+x.qty*x.price,0);const preview=['Konfirmasi pembuatan PDF:',o.kind==='invoice'?'INVOICE':'PENAWARAN','Pelanggan: '+o.customer,'PIC: '+(o.attention||'—'),...rows.map((x,i)=>(i+1)+'. '+x.name+' ('+x.qty+' '+x.unit+' × '+idr(x.price)+')'+(x.note?' — '+x.note:'')),'Diskon: '+idr(o.discount),'TOTAL: '+idr(subtotal-o.discount)].join('\n');if(!window.confirm(preview))return false;const response=await api('/documents','POST',o);message('PDF '+response.number+' berhasil dibuat')});addDocRow();$('#add-doc-item').onclick=addDocRow}
async function fileToBase64(file){
 if(!['image/jpeg','image/png','image/webp'].includes(file.type))throw Error('Pilih JPG, PNG, atau WebP.');
 if(file.size>5*1024*1024)throw Error('Maksimal 5 MB per foto.');
 return await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(Error('Gagal membaca foto'));reader.readAsDataURL(file)});
}
async function photoDialog(jid){
 const job=S.jobs.find(j=>j.id===jid);
 if(!job){message('Pekerjaan tidak ditemukan',true);return}
 $('#modal-content').innerHTML=`<div class="modal-head"><h2>📷 Foto barang — Servis #${jid}</h2><button type="button" class="close-btn" id="close-dialog" aria-label="Tutup">×</button></div><div class="photo-dialog-body"><p class="photo-job">${esc(job.customer)} · ${esc(job.machine)}</p><p class="settings-note">Foto tersimpan untuk tiket ini dan dapat diminta melalui Telegram: <b>foto servis #${jid}</b>.</p><div class="job-photo-grid" id="job-photo-grid"></div><div class="photo-upload-box"><label for="job-photo-input">Tambah foto barang (JPG/PNG/WebP, max 5 MB/foto; max 8 foto/tiket)</label><input type="file" id="job-photo-input" accept="image/jpeg,image/png,image/webp" multiple><label for="job-photo-caption">Keterangan foto (opsional)</label><input type="text" id="job-photo-caption" maxlength="180" placeholder="Contoh: PCB sebelum dibongkar"><div class="modal-actions"><button type="button" class="btn-light" id="cancel-photo">Tutup</button><button type="button" class="btn-primary" id="upload-photo">Unggah foto</button></div></div></div>`;
 $('#modal').showModal();
 const close=()=>{$('#modal').close();navigate('jobs')};$('#close-dialog').onclick=$('#cancel-photo').onclick=close;
 async function reload(){
   const photos=await api(`/jobs/${jid}/photos`);
   $('#job-photo-grid').innerHTML=photos.length?photos.map(p=>`<div class="job-photo-card"><a href="/api/jobs/photos/${p.id}" target="_blank" rel="noopener" title="Lihat foto asli"><img loading="lazy" src="/api/jobs/photos/${p.id}" alt="Foto pekerjaan servis #${jid}"></a><small>${esc(p.caption||'Foto barang')} · ${ts(p.created_at)}</small><button type="button" class="mini-btn danger-text" data-delete-photo="${p.id}">Hapus</button></div>`).join(''):`<div class="empty">Belum ada foto untuk pekerjaan ini.</div>`;
   $('#job-photo-grid').querySelectorAll('[data-delete-photo]').forEach(b=>b.onclick=async()=>{
     if(!window.confirm('Hapus foto ini dari pekerjaan #'+jid+'?'))return;
     try{await api('/jobs/photos/'+b.dataset.deletePhoto,'DELETE',{});message('Foto dihapus');await reload()}catch(e){message(e.message,true)}
   });
 }
 await reload();
 $('#upload-photo').onclick=async()=>{
   const btn=$('#upload-photo');const files=[...$('#job-photo-input').files];
   if(!files.length){message('Pilih foto terlebih dahulu',true);return}
   btn.disabled=true;
   let done=0;
   try{
     for(const file of files){
       const encoded=await fileToBase64(file);
       await api(`/jobs/${jid}/photos`,'POST',{image_base64:encoded,caption:$('#job-photo-caption').value.trim()});
       done++;
     }
     message(`${done} foto berhasil diunggah ke servis #${jid}`);
     $('#job-photo-input').value='';$('#job-photo-caption').value='';
     S.jobs=await api('/jobs');await reload();
   }catch(e){message(e.message,true);if(done){S.jobs=await api('/jobs');await reload()}}
   finally{btn.disabled=false}
 };
}

async function navigate(v){S.view=v;closeMobileSidebar();document.querySelectorAll('[data-view]').forEach(x=>x.classList.toggle('active',x.dataset.view===v&&x.classList.contains('nav-link')));const names={overview:'Ringkasan',customers:'Pelanggan',jobs:'Pekerjaan servis',documents:'Penawaran & invoice',finance:'Keuangan',reminders:'Pengingat',server:'VPS & sistem',settings:'Pengaturan'};$('#current-page').textContent=names[v]||v;$('#view').innerHTML='<div class="empty">Memuat data...</div>';try{await ({overview:showOverview,customers:showCustomers,jobs:showJobs,documents:showDocuments,finance:showFinance,reminders:showReminders,server:showServer,settings:showSettings}[v]||showOverview)()}catch(e){$('#view').innerHTML=`<div class="panel"><div class="empty">Gagal memuat data: ${esc(e.message)} <button class="btn-light" data-action="refresh">Coba lagi</button></div></div>`;message(e.message,true)}}
// Responsive auto-hide navigation. The collapsed rail expands on mouse hover or keyboard focus.
function setPinnedSidebar(pinned){
 const root=$('#app-layout'),toggle=$('#menu-toggle');
 root.classList.toggle('sidebar-pinned',Boolean(pinned));
 toggle.setAttribute('aria-expanded',String(Boolean(pinned)));
 toggle.setAttribute('aria-label',pinned?'Aktifkan sidebar otomatis':'Sematkan sidebar');
 toggle.setAttribute('title',pinned?'Aktifkan sidebar otomatis':'Sematkan sidebar');
 try{localStorage.setItem('tosbot-sidebar-pinned',pinned?'1':'0')}catch(e){}
}
function closeMobileSidebar(){
 const sb=$('#sidebar'),backdrop=$('#sidebar-backdrop');
 sb.classList.remove('open');
 backdrop.classList.remove('visible');
 if(window.matchMedia('(max-width:760px)').matches){$('#menu-toggle').setAttribute('aria-expanded','false')}
}
function initSidebar(){
 const toggle=$('#menu-toggle'),sb=$('#sidebar'),backdrop=$('#sidebar-backdrop');
 let pinned=false;try{pinned=localStorage.getItem('tosbot-sidebar-pinned')==='1'}catch(e){}
 setPinnedSidebar(pinned);
 toggle.onclick=()=>{
  if(window.matchMedia('(max-width:760px)').matches){
   const expanded=sb.classList.toggle('open');
   backdrop.classList.toggle('visible',expanded);
   toggle.setAttribute('aria-expanded',String(expanded));
   toggle.setAttribute('aria-label',expanded?'Tutup menu':'Buka menu');
  }else{setPinnedSidebar(!$('#app-layout').classList.contains('sidebar-pinned'))}
 };
 backdrop.onclick=()=>{closeMobileSidebar();toggle.focus()};
 document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&sb.classList.contains('open')){closeMobileSidebar();toggle.focus()}});
 window.addEventListener('resize',()=>{if(!window.matchMedia('(max-width:760px)').matches){closeMobileSidebar();toggle.setAttribute('aria-expanded',String($('#app-layout').classList.contains('sidebar-pinned')))}});
}
document.addEventListener('click',async e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.view){b.blur();navigate(b.dataset.view);return}const a=b.dataset.action,id=Number(b.dataset.id);if(!a)return;try{if(a==='refresh')navigate(S.view);if(a==='newcustomer')customerModal();if(a==='editcustomer')customerModal(id);if(a==='newjob')await jobModal();if(a==='jobphotos')await photoDialog(id);if(a==='newmoney')moneyModal();if(a==='newdocument')documentModal()}catch(ex){message(ex.message,true)}});
document.addEventListener('change',async e=>{const el=e.target;if(!el.matches('[data-status]'))return;try{await api(`/jobs/${Number(el.dataset.status)}/status`,'PATCH',{status:el.value});message('Status berhasil diperbarui')}catch(ex){message(ex.message,true);navigate('jobs')}});
window.addEventListener('DOMContentLoaded',async()=>{try{const me=await api('/me');S.csrf=me.csrf;S.username=me.username;$('#username').textContent=me.username;$('#avatar').textContent=me.username[0].toUpperCase();$('#current-date').textContent=new Date().toLocaleDateString('id-ID',{day:'2-digit',month:'long',year:'numeric',timeZone:'Asia/Jakarta'});$('#logout').onclick=async()=>{try{await api('/logout','POST',{})}finally{location.href='/'}};initSidebar();try{await refreshBranding()}catch(e){console.warn('Branding belum termuat')}navigate('overview')}catch(ex){location.href='/'}});
