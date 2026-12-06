from pathlib import Path
import shutil,subprocess,pytest
ROOT=Path(__file__).resolve().parents[1]
def test_business_cards_and_warning(tmp_path):
    if not shutil.which('node'):pytest.skip('Node unavailable')
    p=tmp_path/'probe.cjs'
    p.write_text("""const fs=require('fs'),vm=require('vm'),assert=require('assert');
const ctx={document:{addEventListener:()=>{}},window:{addEventListener:()=>{}},console};
vm.createContext(ctx);vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),ctx);
const d={business:{offer_total:2000000,offer_count:2,outstanding:500000,paid:100000,overdue:300000,tracked_count:3,untracked_count:7,review_count:1,missing_tracked_count:1},snapshot:{available:true,age_seconds:601}};
const html=ctx.businessOverview(d);
for(const s of ['Nilai penawaran aktif','Rp2.000.000','Piutang terverifikasi','Rp500.000','Pembayaran terlacak','Rp100.000','Piutang lewat jatuh tempo','Rp300.000','7 invoice belum diverifikasi','1 invoice perlu diperiksa','1 akun invoice','Snapshot Telegram lebih dari 5 menit','bukan arus kas'])assert(html.includes(s),s);
assert(ctx.businessOverview({}).includes('belum tersedia'));
""")
    r=subprocess.run(['node',str(p),str(ROOT/'app/static/app.js')],capture_output=True,text=True,timeout=10)
    assert r.returncode==0,r.stdout+r.stderr
