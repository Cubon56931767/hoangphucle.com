"""Tùy biến trang Bảng tin thế giới (bản tự chạy của World Monitor) mà không phải build lại image.

World Monitor (https://github.com/koala73/worldmonitor) dùng giấy phép AGPL-3.0. Trang the-gioi.hoangphucle.com chạy
image dựng sẵn của dự án gốc; phần sửa duy nhất là file dashboard.html do script này viết lại rồi gắn đè vào container
(xem docker-compose.override.yml). Script này, cùng commit gốc ghi trong dashboard.html, là toàn bộ mã nguồn đã sửa.

Script làm năm việc với dashboard.html lấy từ image gốc:
1. Đổi tên hiển thị thành "Bảng tin thế giới" (cả tiêu đề tab mà app tự đặt lại lúc chạy), ẩn dải quảng cáo gói Pro,
   và chặn máy tìm kiếm lập chỉ mục (đây không phải trang chính thức).
2. Gắn một dải nhỏ góc dưới: quay về hoangphucle.com, ghi "dựa trên World Monitor (AGPL-3.0)", đường dẫn mã nguồn, và
   dòng chủ quyền như mọi trang có bản đồ của hoangphucle.com (bản đồ gốc có thể ghi tên hay ranh giới khác).
3. Với khách lần đầu (không có ?lang=en): giao diện tiếng Việt, bật thêm bảng tỉ giá, lịch kinh tế, nhiệt đồ ngành,
   crypto, xếp thị trường, hàng hoá, tỉ giá, dự đoán Polymarket lên đầu; tắt các lớp quân sự, căn cứ, tàu, máy bay.
   Đường dẫn có ?lang=en (từ phần tiếng Anh của trang) giữ nguyên bản gốc, không đặt gì.
4. Lần ghé sau: bật ba nguồn tin Việt (VnExpress, Tuoi Tre News, Thanh Niên) nếu đang bị tắt.
5. Giao diện tiếng Việt: ô "Tóm tắt thế giới" lấy bản dịch tiếng Việt (khoá bootstrap insightsVi) thay bản tiếng Anh.

Mọi mặc định chỉ đặt một lần; khách đổi gì trong phần Cài đặt thì giữ theo khách.

Cách dùng:  python3 tuy_bien.py <dashboard.html gốc> <file ra> <commit gốc>
"""
import html
import re
import sys

TEN = "Bảng tin thế giới"
TRANG_CHU = "https://hoangphucle.com"
MA_NGUON = "https://github.com/Cubon56931767/hoangphucle.com/tree/main/the-gioi"
GOC = "https://github.com/koala73/worldmonitor"
NONCE = "wm-static-bootstrap"

# Đặt trước script module của app, nên chạy trước khi app đọc localStorage. Tên khoá và định dạng lấy từ mã gốc:
# src/services/i18n.ts (wm-locale-explicit), src/config/variants/base.ts (worldmonitor-layers, worldmonitor-panels,
# worldmonitor-disabled-feeds), src/App.ts (panel-order và các mốc chuyển đổi bố cục).
MAC_DINH = r"""(function(){try{
var L=localStorage,q=new URLSearchParams(location.search);
if(q.get('lang')==='en')return;
if(!L.getItem('hpl-mac-dinh-v1')){
 if(!L.getItem('wm-locale-explicit'))L.setItem('wm-locale-explicit','vi');
 L.setItem('worldmonitor-panel-layout-variant','full');
 L.setItem('worldmonitor-layout-reset-v2.5','done');
 L.setItem('worldmonitor-panel-order-v1.9','done');
 L.setItem('worldmonitor-layers',JSON.stringify({military:false,bases:false,ais:false,flights:false,
  natural:true,weather:true,conflicts:true,economic:true}));
 L.setItem('worldmonitor-panels',JSON.stringify({
  fx:{name:'FX Rates',enabled:true,priority:1},
  'economic-calendar':{name:'Economic Calendar',enabled:true,priority:1},
  heatmap:{name:'Sector Heatmap',enabled:true,priority:2},
  crypto:{name:'Crypto',enabled:true,priority:2}}));
 L.setItem('panel-order',JSON.stringify(['markets','commodities','fx','polymarket','economic-calendar',
  'heatmap','asia','crypto']));
 L.setItem('panel-order-bottom-set','[]');
 L.setItem('hpl-mac-dinh-v1','1');
}
if(!L.getItem('hpl-tin-viet-v1')&&L.getItem('worldmonitor-country-coverage-optin-v1')==='done'){
 var bo=['VnExpress','Tuoi Tre News','Thanh Niên'],tat=JSON.parse(L.getItem('worldmonitor-disabled-feeds')||'[]');
 if(Array.isArray(tat))L.setItem('worldmonitor-disabled-feeds',JSON.stringify(tat.filter(function(t){return bo.indexOf(t)<0})));
 L.setItem('hpl-tin-viet-v1','1');
}
}catch(e){}})();"""

# Ô "Tóm tắt thế giới" (AI Insights) đọc khoá news:insights:v1, chỉ có tiếng Anh. Khi giao diện là tiếng Việt, bọc fetch:
# mỗi lần app gọi /api/bootstrap lấy khoá insights (tier=fast lúc tải trang, hay keys=insights khi tải lại), lấy thêm
# /api/bootstrap?keys=insightsVi&public=1 (dich_insights.py ghi, va_bootstrap.py mở khoá) và thay data.insights bằng bản
# Việt, chỉ khi hai bản cùng generatedAt. Thiếu, cũ hơn, lỗi mạng: giữ nguyên bản tiếng Anh. Ngôn ngữ xác định như DAI_SCRIPT
# (?lang=, rồi wm-locale-explicit, mặc định vi). Tiếng Anh không đổi gì.
INSIGHTS_VI = r"""(function(){try{
var q=new URLSearchParams(location.search).get('lang'),l=q||localStorage.getItem('wm-locale-explicit')||'vi';
if(l.indexOf('vi')!==0||typeof fetch!=='function')return;
var go=fetch.bind(window);
window.fetch=function(a,b){
 var u=typeof a==='string'?a:(a&&a.url)||String(a||'');
 if(u.indexOf('/api/bootstrap')<0||u.indexOf('insightsVi')>=0||!/tier=fast|keys=[^&]*insights/.test(u))return go(a,b);
 return go(a,b).then(function(r){
  if(!r||!r.ok)return r;
  return Promise.all([r.clone().json(),go('/api/bootstrap?keys=insightsVi&public=1').then(function(x){return x.ok?x.json():null}).catch(function(){return null})])
  .then(function(v){
   var d=v[0],vi=v[1]&&v[1].data&&v[1].data.insightsVi,en=d&&d.data&&d.data.insights;
   if(!(en&&vi&&vi.generatedAt&&vi.generatedAt===en.generatedAt))return r;
   d.data.insights=vi;
   var h=new Headers(r.headers);h.delete('content-length');h.delete('content-encoding');
   return new Response(JSON.stringify(d),{status:r.status,statusText:r.statusText,headers:h});
  }).catch(function(){return r});
 });
};
}catch(e){}})();"""

# Dải ghi nguồn. Chữ theo ngôn ngữ đang dùng (tiếng Anh khi ?lang=en hay khách đã chọn tiếng Anh).
# Ẩn dải quảng cáo gói Pro của dự án gốc (src/components/ProBanner.ts): bản tự chạy không bán gói nào.
AN_PRO = "<style>.pro-banner,.pro-banner-slot{display:none!important}</style>"

DAI = """<div id="hpl-dai" style="position:fixed;left:8px;bottom:8px;z-index:2147483000;font:12px/1.4 system-ui,sans-serif;
background:rgba(10,15,10,.82);color:#e8efe8;border:1px solid rgba(255,255,255,.18);border-radius:6px;padding:4px 8px;
max-width:calc(100vw - 16px)"><a href="{trang_chu}" style="color:#9fe0a8;text-decoration:none">&#8592; hoangphucle.com</a>
<span id="hpl-chu"> &middot; Bản tự chạy, không chính thức, dựa trên <a href="{goc}" style="color:inherit">World Monitor</a>
(AGPL-3.0) &middot; <a href="{ma_nguon}" style="color:inherit">mã nguồn</a></span>
<br><strong style="color:#ffd84d">&#9733; Quần đảo Hoàng Sa và quần đảo Trường Sa là của Việt Nam.</strong></div>"""

DAI_SCRIPT = r"""(function(){function f(){var s=document.getElementById('hpl-chu');if(!s)return;
var q=new URLSearchParams(location.search).get('lang'),l=q||localStorage.getItem('wm-locale-explicit')||'vi';
if(l.indexOf('vi')!==0)s.innerHTML=' &middot; Unofficial self-hosted copy based on <a href="GOC" style="color:inherit">World Monitor</a> (AGPL-3.0) &middot; <a href="NGUON" style="color:inherit">source</a>';}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',f);else f();
function ten(){var l=document.documentElement.lang||new URLSearchParams(location.search).get('lang')||'vi',
m=l.indexOf('vi')===0?'Bảng tin thế giới | hoangphucle.com':'World dashboard | hoangphucle.com (based on World Monitor)';
if(document.title!==m&&/World Monitor/.test(document.title))document.title=m;}
ten();new MutationObserver(ten).observe(document.head,{childList:true,subtree:true,characterData:true});
new MutationObserver(ten).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});})();"""


def thay_mot(pattern, repl, text, flags=0):
    """Thay đúng một chỗ; không thấy thì báo lỗi (image gốc đổi cấu trúc thì phải xem lại script)."""
    out, n = re.subn(pattern, repl, text, count=1, flags=flags)
    if n != 1:
        raise SystemExit(f"Không tìm thấy mẫu: {pattern}")
    return out


def tuy_bien(goc_html, commit):
    if "hpl-dai" in goc_html:
        raise SystemExit("File này đã tùy biến rồi, hãy lấy lại dashboard.html gốc từ image.")
    if f'nonce="{NONCE}"' not in goc_html:
        raise SystemExit("dashboard.html gốc không còn nonce wm-static-bootstrap, script mặc định sẽ bị CSP chặn.")
    tieu_de = f"{TEN} | hoangphucle.com (dựa trên World Monitor)"
    out = thay_mot(r"<title>.*?</title>", f"<title>{html.escape(tieu_de)}</title>", goc_html, re.S)
    out = re.sub(r'(<meta name="robots" content=")[^"]*"', r'\1noindex, nofollow"', out, count=1)
    out = re.sub(r'(<meta name="application-name" content=")[^"]*"', rf'\1{TEN}"', out, count=1)
    out = re.sub(r'(<meta property="og:site_name" content=")[^"]*"', rf'\1{TEN}"', out, count=1)
    ghi_chu = (f"<!-- {TEN}: bản tự chạy của World Monitor ({GOC}, AGPL-3.0), commit gốc {html.escape(commit)}. "
               f"Phần sửa: {MA_NGUON} -->\n")
    mac_dinh = f'<script nonce="{NONCE}">{MAC_DINH}</script>\n<script nonce="{NONCE}">{INSIGHTS_VI}</script>\n'
    out = thay_mot(r"(<head[^>]*>)", lambda m: m.group(1) + "\n" + ghi_chu + mac_dinh + AN_PRO + "\n", out)
    dai = DAI.format(trang_chu=TRANG_CHU, goc=GOC, ma_nguon=MA_NGUON)
    dai_script = DAI_SCRIPT.replace("GOC", GOC).replace("NGUON", MA_NGUON)
    out = thay_mot(r"(</body>)", lambda m: dai + f'\n<script nonce="{NONCE}">{dai_script}</script>\n' + m.group(1),
                   out)
    return out


def main(argv):
    if len(argv) != 4:
        raise SystemExit(__doc__)
    with open(argv[1], encoding="utf-8") as f:
        goc = f.read()
    with open(argv[2], "w", encoding="utf-8") as f:
        f.write(tuy_bien(goc, argv[3]))


if __name__ == "__main__":
    main(sys.argv)
