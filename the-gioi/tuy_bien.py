"""Tùy biến trang Bảng tin thế giới (bản tự chạy của World Monitor) mà không phải build lại image.

World Monitor (https://github.com/koala73/worldmonitor) dùng giấy phép AGPL-3.0. Trang the-gioi.hoangphucle.com chạy
image dựng sẵn của dự án gốc; phần sửa duy nhất là file dashboard.html do script này viết lại rồi gắn đè vào container
(xem docker-compose.override.yml). Script này, cùng commit gốc ghi trong dashboard.html, là toàn bộ mã nguồn đã sửa.

Script làm bảy việc với dashboard.html lấy từ image gốc:
1. Đổi tên hiển thị thành "Bảng tin thế giới" (cả tiêu đề tab mà app tự đặt lại lúc chạy), ẩn dải quảng cáo gói Pro,
   và chặn máy tìm kiếm lập chỉ mục (đây không phải trang chính thức).
2. Gắn một dải nhỏ góc dưới: quay về hoangphucle.com, ghi "dựa trên World Monitor (AGPL-3.0)", đường dẫn mã nguồn, và
   dòng chủ quyền như mọi trang có bản đồ của hoangphucle.com (bản đồ gốc có thể ghi tên hay ranh giới khác).
3. Với khách lần đầu (không có ?lang=en): giao diện tiếng Việt, bật thêm bảng tỉ giá, lịch kinh tế, nhiệt đồ ngành,
   crypto, xếp thị trường, hàng hoá, tỉ giá, dự đoán Polymarket lên đầu; tắt các lớp quân sự, căn cứ, tàu, máy bay.
   Đường dẫn có ?lang=en (từ phần tiếng Anh của trang) giữ nguyên bản gốc, không đặt gì.
4. Lần ghé sau: bật ba nguồn tin Việt (VnExpress, Tuoi Tre News, Thanh Niên) nếu đang bị tắt.
5. Giao diện tiếng Việt: ô "Tóm tắt thế giới" lấy bản dịch tiếng Việt (khoá bootstrap insightsVi) thay bản tiếng Anh.
6. Đăng nhập bằng tài khoản hoangphucle.com (nút Sign in, ô tài khoản, mở WM Analyst và bảng Pro theo hạng; xem DANG_NHAP).
7. Giao diện tiếng Việt: dịch các chữ tiếng Anh viết thẳng trong mã gốc (thanh tab điện thoại, nút sáng tối, Tin vui).

Mọi mặc định chỉ đặt một lần; khách đổi gì trong phần Cài đặt thì giữ theo khách.

Cách dùng:  python3 tuy_bien.py <dashboard.html gốc> <file ra> <commit gốc>
"""
import html
import json
import re
import sys

TEN = "Bảng tin thế giới"
TRANG_CHU = "https://hoangphucle.com"
MA_NGUON = "https://github.com/Cubon56931767/hoangphucle.com/tree/main/the-gioi"
GOC = "https://github.com/koala73/worldmonitor"
NONCE = "wm-static-bootstrap"

# Biến thể (Tech, Finance...) chọn bằng ?variant=<tên> trên cùng tên miền; nhớ trong sessionStorage để tải lại vẫn giữ (app
# tự xoá tham số khỏi URL). Gói JS đã vá (va_bien_the.py) đọc window.hplBienThe. Không có tham số thì là bản chính "full".
BIEN_THE = r"""(function(){try{
var v=new URLSearchParams(location.search).get('variant'),ok=['full','tech','finance','happy','commodity','energy'];
if(ok.indexOf(v)>=0)sessionStorage.setItem('hpl-bien-the',v);else v=sessionStorage.getItem('hpl-bien-the');
window.hplBienThe=ok.indexOf(v)>=0?v:'full';
// App tự viết lại URL (zoom, lớp bản đồ...) và bỏ tham số lạ; thêm lại để chia sẻ liên kết vẫn đúng biến thể.
['replaceState','pushState'].forEach(function(m){var g=history[m].bind(history);history[m]=function(s,t,u){
 try{if(u&&window.hplBienThe!=='full'){var x=new URL(u,location.href);if(!x.searchParams.has('variant')){x.searchParams.set('variant',window.hplBienThe);u=x.toString()}}}catch(e){}
 return g(s,t,u)}});
}catch(e){window.hplBienThe='full'}})();"""

# Đặt trước script module của app, nên chạy trước khi app đọc localStorage. Tên khoá và định dạng lấy từ mã gốc:
# src/services/i18n.ts (wm-locale-explicit), src/config/variants/base.ts (worldmonitor-layers, worldmonitor-panels,
# worldmonitor-disabled-feeds), src/App.ts (panel-order và các mốc chuyển đổi bố cục).
MAC_DINH = r"""(function(){try{
var L=localStorage,q=new URLSearchParams(location.search);
// Bản gốc mỗi biến thể một tên miền nên mỗi biến thể có bố cục bảng và lớp bản đồ riêng. Cùng một tên miền thì phải tự tách:
// khi đổi biến thể, cất bộ khoá bố cục của biến thể cũ vào hpl-luu-<tên> và nạp bộ đã cất của biến thể mới (chưa có thì để
// trống cho app dùng bố cục gốc của biến thể đó).
var K=['worldmonitor-panels','worldmonitor-layers','panel-order','panel-order-bottom-set','worldmonitor-panel-layout-variant',
 'worldmonitor-layout-reset-v2.5','worldmonitor-panel-order-v1.9'],cur=window.hplBienThe,da=L.getItem('hpl-bien-the-da-ap')||'full';
if(cur&&da!==cur){var c={};K.forEach(function(k){var v=L.getItem(k);if(v!==null)c[k]=v;L.removeItem(k)});
 L.setItem('hpl-luu-'+da,JSON.stringify(c));
 var n=JSON.parse(L.getItem('hpl-luu-'+cur)||'null');if(n)for(var k in n)L.setItem(k,n[k]);
 L.setItem('hpl-bien-the-da-ap',cur);}
if(q.get('lang')==='en')return;
if(!L.getItem('wm-locale-explicit'))L.setItem('wm-locale-explicit','vi');
// v2 (13/12/2026): bớt bảng bật mặc định cho thoáng, chỉ còn tỉ giá thêm vào; khách đã nhận v1 được áp lại một lần.
if(window.hplBienThe==='full'&&!L.getItem('hpl-mac-dinh-v2')){
 L.setItem('worldmonitor-panel-layout-variant','full');
 L.setItem('worldmonitor-layout-reset-v2.5','done');
 L.setItem('worldmonitor-panel-order-v1.9','done');
 L.setItem('worldmonitor-layers',JSON.stringify({military:false,bases:false,ais:false,flights:false,
  natural:true,weather:true,conflicts:true,economic:true}));
 L.setItem('worldmonitor-panels',JSON.stringify({fx:{name:'FX Rates',enabled:true,priority:1}}));
 L.setItem('panel-order',JSON.stringify(['markets','commodities','fx','polymarket']));
 L.setItem('panel-order-bottom-set','[]');
 L.setItem('hpl-mac-dinh-v2','1');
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

# ĐĂNG NHẬP VÀ PRO. Nút Sign in đăng nhập bằng tài khoản hoangphucle.com (tài khoản LaTeX Editor, hạng đồng bộ với trợ lý),
# qua /hpl/dang-nhap do Flask trả lời (trang/the_gioi.py). Hạng Thân thiết, Chủ trang mở các bảng Pro (máy chủ báo
# /api/selfhost-key "active", cách bản gốc dành cho bản tự chạy); Cơ bản, Bạn bè chỉ mở WM Analyst có hạn mức
# (va_dang_nhap.py). Máy chủ kiểm hạng, lượt cho mọi API Pro; phần dưới đây chỉ là giao diện.
# Luôn ẩn (dẫn tới trang mua gói Pro của dự án gốc, hay cần dịch vụ bản tự chạy không có):
#   .pro-banner, .pro-banner-slot       dải mời nâng cấp Pro trên cùng
#   .mobile-panel-nav-chip-pro          chip "PRO" ở thanh chọn bảng trên điện thoại
#   .widget-pro-badge, .ai-widget-block-pro, .mcp-panel-block   mục Pro trong cửa sổ thêm bảng (widget AI, MCP)
#   .layer-toggle-locked, .framework-settings-btn--locked        lớp bản đồ và nút cài đặt khung phân tích còn khoá
#   a[href*="/pro#"], a[href$="/pro"]                  liên kết "Pricing" và các đường dẫn /pro trong menu và chân trang
#   [data-panel="latest-brief"]         Latest Brief: cần tài khoản Clerk và bản tin soạn riêng từng người, bản tự chạy không có
# Ẩn khi chưa đăng nhập (lớp hpl-dn trên <html>): ô WM Analyst (.analyst-*). Ẩn khi chưa ở hạng Pro (lớp hpl-pro): nút
# xuất dữ liệu. Đã đăng nhập thì nút Sign in gốc nhường chỗ cho ô tài khoản #hpl-tk (tên, hạng, lượt còn lại, Đăng xuất).
# Bảng còn khoá vẫn hiện, nút "Đăng nhập để mở khoá" của chúng dẫn tới /hpl/dang-nhap.
AN_DANG_NHAP = (".pro-banner,.pro-banner-slot,.mobile-panel-nav-chip-pro,.widget-pro-badge,.ai-widget-block-pro,"
                ".mcp-panel-block,.layer-toggle-locked,.framework-settings-btn--locked,a[href*=\"/pro#\"],a[href$=\"/pro\"],"
                "[data-panel=\"latest-brief\"],"
                "html:not(.hpl-dn) .analyst-mobile-strip,html:not(.hpl-dn) .analyst-hud-dock,"
                "html:not(.hpl-dn) .analyst-floating-backdrop,html:not(.hpl-dn) .analyst-floating-window,"
                "html:not(.hpl-pro) .export-panel-container,"
                "html.hpl-dn .auth-widget-mount,html.hpl-dn #mobileAuthFallback,html.hpl-dn #mobileAuthWidgetMount,html.hpl-dn .hpl-vao"
                "{display:none!important}")
TAI_KHOAN_CSS = """.hpl-vao{cursor:pointer}
@media(max-width:767px){#hpl-vao{display:none}}
@media(min-width:768px){#hpl-vao-dt{display:none}}
#hpl-tk,#hpl-tk-dt{display:none}
html.hpl-dn #hpl-tk{display:inline-flex;align-items:center;gap:6px;margin-left:6px;white-space:nowrap;font:12px/1.2 system-ui,sans-serif}
html.hpl-dn #hpl-tk-dt{display:flex;flex-wrap:wrap;align-items:center;gap:6px;font:13px/1.3 system-ui,sans-serif}
.hpl-tk-ten{font-weight:600}.hpl-tk-hang{opacity:.75}
.hpl-tk-ra{font:inherit;color:inherit;background:transparent;border:1px solid rgba(127,127,127,.5);border-radius:4px;padding:2px 6px;cursor:pointer}
@media(max-width:767px){html.hpl-dn #hpl-tk{display:none}}
#hpl-bao{position:fixed;left:50%;bottom:calc(var(--hpl-dai-h) + 16px);transform:translateX(-50%);z-index:2147483001;max-width:90vw;
background:#1b1f1b;color:#fff;border:1px solid rgba(255,255,255,.2);border-radius:6px;padding:8px 12px;font:13px/1.4 system-ui,sans-serif;
opacity:0;pointer-events:none;transition:opacity .2s}#hpl-bao.hien{opacity:1}"""

# Chạy trong <head>, trước app. Đọc cookie hpl_tg_dn (Flask đặt khi đăng nhập; p là hạng Pro, a là chỉ WM Analyst) để đặt
# lớp trên <html> và window.hplAnalyst ngay từ đầu, rồi hỏi /hpl/toi để vẽ ô tài khoản. Nút Sign in (thanh trên, menu điện
# thoại) và các nút mở khoá (bảng Pro, ô Bản tin tình báo của bảng quốc gia, giới hạn số tab) dẫn tới /hpl/dang-nhap; đã đăng nhập mà bảng vẫn khoá thì báo cần hạng Thân thiết.
# Lỗi của WM Analyst từ Flask (hết lượt 429, chưa đăng nhập 401, chưa bật 503) có câu tiếng Việt trong JSON: hiện thành
# thông báo nhỏ, vì app gốc chỉ in "Error 429". Tên người dùng chỉ gán bằng textContent.
DANG_NHAP = r"""(function(){try{
var d=document.documentElement,m=document.cookie.match(/(?:^|;\s*)hpl_tg_dn=([ap])/);
window.hplAnalyst=!!m;if(m){d.classList.add('hpl-dn');if(m[1]==='p')d.classList.add('hpl-pro')}
var vi=(new URLSearchParams(location.search).get('lang')||localStorage.getItem('wm-locale-explicit')||'vi').indexOf('vi')===0;
var EN={'co-ban':'Basic','ban':'Friend','than-thiet':'Close friend','chu':'Owner'},st=null,go=window.fetch&&window.fetch.bind(window);
function bao(t){var b=document.getElementById('hpl-bao');if(!b){b=document.createElement('div');b.id='hpl-bao';b.setAttribute('role','status');document.body.appendChild(b)}
 b.textContent=t;b.classList.add('hien');clearTimeout(b._t);b._t=setTimeout(function(){b.classList.remove('hien')},6000)}
document.addEventListener('click',function(e){var t=e.target&&e.target.closest&&e.target.closest('.auth-signin-btn,#mobileAuthFallback,.panel-locked-cta,.tab-cap-notice-cta');
 if(!t)return;e.preventDefault();e.stopImmediatePropagation();
 if((t.classList.contains('panel-locked-cta')||t.classList.contains('tab-cap-notice-cta'))&&window.hplAnalyst){bao(vi?'Bảng này dành cho hạng Thân thiết trở lên.':'This panel needs the Close friend tier or higher.');return}
 location.href='/hpl/dang-nhap'},true);
if(go)window.fetch=function(a,b){var u=typeof a==='string'?a:(a&&a.url)||String(a||''),p=go(a,b);
 if(u.indexOf('/api/chat-analyst')<0)return p;
 return p.then(function(r){if(r&&(r.status===429||r.status===401||r.status===503))r.clone().json().then(function(j){if(j&&j.loi)bao(vi?j.loi:(r.status===429?'Daily WM Analyst limit reached.':'Please sign in again.'))}).catch(function(){});return r})};
function ra(){go('/hpl/dang-xuat',{method:'POST',credentials:'same-origin',headers:{'X-HPL-CSRF':(st&&st.csrf)||''}}).catch(function(){}).then(function(){location.reload()})}
function o(s){var c=document.createElement('span'),a=document.createElement('span'),h=document.createElement('span'),x=document.createElement('button');
 var l=s.con_luot===null?(vi?'không giới hạn lượt':'unlimited'):(vi?'còn '+s.con_luot+'/'+s.luot_ngay+' lượt Analyst':s.con_luot+'/'+s.luot_ngay+' Analyst left');
 a.className='hpl-tk-ten';a.textContent=s.ten;h.className='hpl-tk-hang';h.textContent=(vi?s.ten_hang:(EN[s.hang]||s.hang))+' · '+l;
 x.type='button';x.className='hpl-tk-ra';x.textContent=vi?'Đăng xuất':'Sign out';x.addEventListener('click',ra);
 c.appendChild(a);c.appendChild(h);c.appendChild(x);return c}
function gan(s){var w=document.getElementById('authWidgetMount'),mb=document.querySelector('.mobile-menu-account');
 if(w&&!document.getElementById('hpl-tk')){var c=o(s);c.id='hpl-tk';w.parentNode.insertBefore(c,w.nextSibling)}
 if(mb&&!document.getElementById('hpl-tk-dt')){var c2=o(s);c2.id='hpl-tk-dt';mb.appendChild(c2)}
 return !!(w&&mb)}
function vao(){var w=document.getElementById('authWidgetMount'),mb=document.querySelector('.mobile-menu-account'),ten=vi?'Đăng nhập':'Sign in';
 if(w&&!document.getElementById('hpl-vao')){var b=document.createElement('button');b.id='hpl-vao';b.type='button';b.className='auth-signin-btn hpl-vao';b.textContent=ten;w.parentNode.insertBefore(b,w.nextSibling)}
 if(mb&&!document.getElementById('hpl-vao-dt')){var b2=document.createElement('button');b2.id='hpl-vao-dt';b2.type='button';b2.className='mobile-auth-fallback auth-signin-btn hpl-vao';b2.textContent=ten;mb.appendChild(b2)}
 return !!(w&&mb)}
function can(f){if(!f()){var mo=new MutationObserver(function(){if(f())mo.disconnect()});mo.observe(document.body,{childList:true,subtree:true});setTimeout(function(){mo.disconnect()},30000)}}
function ve(s){st=s;if(!s||!s.dang_nhap){window.hplAnalyst=false;d.classList.remove('hpl-dn');d.classList.remove('hpl-pro');can(vao);return}
 window.hplAnalyst=true;d.classList.add('hpl-dn');d.classList.toggle('hpl-pro',!!s.pro);
 can(function(){return gan(s)})}
function bat(){if(!m){can(vao);return}if(!go)return;go('/hpl/toi',{credentials:'same-origin',cache:'no-store'}).then(function(r){return r.ok?r.json():null}).then(ve).catch(function(){})}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',bat);else bat();
}catch(e){}})();"""

# Dải ghi nguồn ở đáy trang, nằm ngoài vùng app (không đè bản đồ hay bảng): #app thu bớt phía dưới đúng bằng chiều cao dải
# (biến --hpl-dai-h do script bên dưới đo), thanh tab điện thoại nhích lên trên dải.
DAI_CSS = """:root{--hpl-dai-h:26px}
#hpl-dai{position:fixed;left:0;right:0;bottom:0;z-index:2147483000;box-sizing:border-box;font:11px/1.4 system-ui,sans-serif;
background:#0a0f0a;color:#cfd8cf;border-top:1px solid rgba(255,255,255,.16);padding:3px 10px}
#hpl-dai a{color:inherit}#hpl-dai .hpl-ve{color:#9fe0a8;text-decoration:none}
#hpl-dai strong{color:#ffd84d;font-weight:600}
#app{top:0!important;bottom:var(--hpl-dai-h)!important;height:auto!important;min-height:0!important}
.mobile-tab-bar{bottom:var(--hpl-dai-h)!important}
@media(max-width:767px){#hpl-dai{font-size:10px;padding:3px 8px}}"""
AN_PRO = f"<style>{AN_DANG_NHAP}\n{TAI_KHOAN_CSS}\n{DAI_CSS}</style>"

DAI = """<div id="hpl-dai"><a class="hpl-ve" href="{trang_chu}">&#8592; hoangphucle.com</a>
<span id="hpl-chu"> &middot; Bản tự chạy, không chính thức, dựa trên <a href="{goc}">World Monitor</a>
(AGPL-3.0) &middot; <a href="{ma_nguon}">mã nguồn</a></span>
<span class="hpl-cs"> &middot; <strong>&#9733; Quần đảo Hoàng Sa và quần đảo Trường Sa là của Việt Nam.</strong></span></div>"""

DAI_SCRIPT = r"""(function(){function f(){var s=document.getElementById('hpl-chu');if(!s)return;
var q=new URLSearchParams(location.search).get('lang'),l=q||localStorage.getItem('wm-locale-explicit')||'vi';
if(l.indexOf('vi')!==0)s.innerHTML=' &middot; Unofficial self-hosted copy based on <a href="GOC" style="color:inherit">World Monitor</a> (AGPL-3.0) &middot; <a href="NGUON" style="color:inherit">source</a>';}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',f);else f();
var dai=document.getElementById('hpl-dai');function h(){document.documentElement.style.setProperty('--hpl-dai-h',dai.offsetHeight+'px')}
function tinvui(){var vi=(new URLSearchParams(location.search).get('lang')||localStorage.getItem('wm-locale-explicit')||'vi').indexOf('vi')===0;
if(!vi)return;document.querySelectorAll('.variant-option[data-variant="happy"],.mobile-menu-variant[data-variant="happy"]').forEach(function(a){var l=a.querySelector('.variant-label,.mobile-menu-item-label');
if(l&&l.textContent!=='TIN VUI')l.textContent='TIN VUI';if(a.title&&a.title!=='TIN VUI')a.title='TIN VUI'})}
function dat(){if(dai){h();if(window.ResizeObserver)new ResizeObserver(h).observe(dai)}tinvui();
new MutationObserver(tinvui).observe(document.body,{childList:true,subtree:true})}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',dat);else dat();
function ten(){var l=document.documentElement.lang||new URLSearchParams(location.search).get('lang')||'vi',
m=l.indexOf('vi')===0?'Bảng tin thế giới | hoangphucle.com':'World dashboard | hoangphucle.com (based on World Monitor)';
if(document.title!==m&&/World Monitor/.test(document.title))document.title=m;}
ten();new MutationObserver(ten).observe(document.head,{childList:true,subtree:true,characterData:true});
new MutationObserver(ten).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});})();"""


# Chữ tiếng Anh viết thẳng trong mã gốc (không qua gói ngôn ngữ nên vi-sua.json không với tới): thanh tab dưới cùng trên
# điện thoại, nút đổi giao diện sáng tối trong menu, và biến thể Tin vui (tên bảng, nút lọc, bộ đếm, vài câu trống). Chỉ áp khi
# giao diện là tiếng Việt; thay đúng những nút chữ trùng trọn vẹn một khoá (sau khi bỏ khoảng trắng hai đầu).
DICH_THEM = {
    "Today": "Hôm nay", "Map": "Bản đồ", "Search": "Tìm kiếm", "Alerts": "Cảnh báo", "More": "Thêm",
    "Light Mode": "Giao diện sáng", "Dark Mode": "Giao diện tối",
    "Good News Map": "Bản đồ tin vui", "Good News Feed": "Dòng tin vui", "Human Progress": "Tiến bộ của nhân loại",
    "Live Counters": "Bộ đếm trực tiếp", "Today's Hero": "Người hùng hôm nay", "Breakthroughs": "Đột phá",
    "5 Good Things": "5 điều tốt đẹp", "Conservation Wins": "Thành quả bảo tồn", "Renewable Energy": "Năng lượng tái tạo",
    "Global Giving": "Thiện nguyện toàn cầu", "All": "Tất cả",
    "Science & Health": "Khoa học và sức khoẻ", "Nature & Wildlife": "Thiên nhiên, động vật hoang dã",
    "Humanity & Kindness": "Tình người", "Innovation & Tech": "Đổi mới, công nghệ", "Climate Wins": "Tin vui khí hậu",
    "Culture & Community": "Văn hoá, cộng đồng",
    "Babies Born Today": "Trẻ chào đời hôm nay", "Trees Planted Today": "Cây được trồng hôm nay",
    "Vaccines Administered Today": "Liều vắc xin đã tiêm hôm nay", "Students Graduated Today": "Sinh viên tốt nghiệp hôm nay",
    "Books Published Today": "Sách xuất bản hôm nay", "Renewable MW Installed Today": "MW điện tái tạo lắp mới hôm nay",
    "Life Expectancy": "Tuổi thọ trung bình", "Literacy Rate": "Tỉ lệ biết chữ", "Child Mortality": "Tử vong trẻ em",
    "Extreme Poverty": "Nghèo cùng cực", "Show on map": "Xem trên bản đồ",
    "No hero story available today": "Hôm nay chưa có câu chuyện người hùng",
    "No conservation data available": "Chưa có số liệu bảo tồn",
    "No renewable energy data available": "Chưa có số liệu năng lượng tái tạo",
    "US Installed Capacity (EIA)": "Công suất lắp đặt tại Mỹ (EIA)",
}
DICH_THEM_SCRIPT = r"""(function(){try{
var vi=(new URLSearchParams(location.search).get('lang')||localStorage.getItem('wm-locale-explicit')||'vi').indexOf('vi')===0;
if(!vi||!window.MutationObserver)return;var D=__D__,cho=[],hen=0;
function sua(n){if(n.nodeType===3){var t=n.nodeValue,k=t.trim(),v=D[k];if(!v){var m=/^Data from (\d{4})$/.exec(k);if(m)v='Số liệu năm '+m[1]}
 if(v&&k!==v)n.nodeValue=t.replace(k,v);return}
 if(n.nodeType!==1||n.tagName==='SCRIPT'||n.tagName==='STYLE')return;
 var w=document.createTreeWalker(n,4),x;while((x=w.nextNode()))sua(x)}
function chay(){hen=0;var a=cho;cho=[];a.forEach(sua)}
function bat(){sua(document.body);new MutationObserver(function(ds){ds.forEach(function(d){d.addedNodes.forEach(function(n){cho.push(n)})});
 if(!hen)hen=requestAnimationFrame(chay)}).observe(document.body,{childList:true,subtree:true})}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',bat);else bat();
}catch(e){}})();"""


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
    # Script có sẵn đặt data-variant theo tên miền trước khi app chạy; dùng biến thể đã chọn.
    out = thay_mot(r"if\(!v&&\(h==='localhost'",
                   "if(!v&&window.hplBienThe&&window.hplBienThe!=='full')v=window.hplBienThe;if(!v&&(h==='localhost'", out)
    out = re.sub(r'(<meta name="robots" content=")[^"]*"', r'\1noindex, nofollow"', out, count=1)
    out = re.sub(r'(<meta name="application-name" content=")[^"]*"', rf'\1{TEN}"', out, count=1)
    out = re.sub(r'(<meta property="og:site_name" content=")[^"]*"', rf'\1{TEN}"', out, count=1)
    ghi_chu = (f"<!-- {TEN}: bản tự chạy của World Monitor ({GOC}, AGPL-3.0), commit gốc {html.escape(commit)}. "
               f"Phần sửa: {MA_NGUON} -->\n")
    mac_dinh = f'<script nonce="{NONCE}">{BIEN_THE}</script>\n<script nonce="{NONCE}">{MAC_DINH}</script>\n<script nonce="{NONCE}">{INSIGHTS_VI}</script>\n'
    mac_dinh += f'<script nonce="{NONCE}">{DANG_NHAP}</script>\n'
    out = thay_mot(r"(<head[^>]*>)", lambda m: m.group(1) + "\n" + ghi_chu + mac_dinh + AN_PRO + "\n", out)
    dai = DAI.format(trang_chu=TRANG_CHU, goc=GOC, ma_nguon=MA_NGUON)
    dai_script = DAI_SCRIPT.replace("GOC", GOC).replace("NGUON", MA_NGUON)
    dich_them = DICH_THEM_SCRIPT.replace("__D__", json.dumps(DICH_THEM, ensure_ascii=False))
    out = thay_mot(r"(</body>)", lambda m: dai + f'\n<script nonce="{NONCE}">{dai_script}</script>\n'
                   + f'<script nonce="{NONCE}">{dich_them}</script>\n' + m.group(1), out)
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
