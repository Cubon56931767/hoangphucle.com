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
#   a[href*="worldmonitor.app"], .site-footer-download-link, .mobile-menu-footer-links   liên kết về trang chính thức (tài liệu,
#                                       blog, trạng thái, tải ứng dụng máy tính): không có bản tương đương ở đây
#   .layer-toggle[data-layer=...]       lớp bản đồ không có dữ liệu (LOP_AN)
#   .cdp-follow-btn-host, .cdp-notify-link-host   ngôi sao Follow và nút thông báo của bản gốc: chỉ lưu trong trình duyệt (và
#                                       vướng trần 3 nước rồi đòi Clerk); thay bằng nút Theo dõi lưu theo tài khoản (DANG_NHAP)
#   html.hpl-dn .cdp-third-brief-banner  lời mời "Sign in free" ở lần mở bản tin thứ ba, thừa khi đã đăng nhập
# Khách chưa đăng nhập vẫn thấy nút WM Analyst (.analyst-hud-dock, .analyst-mobile-strip), bấm vào thì tới /hpl/dang-nhap (xem
# DANG_NHAP); cửa sổ hỏi đáp (.analyst-floating-*) thì ẩn vì chưa đăng nhập không hỏi được. Ẩn khi chưa ở hạng Pro (lớp hpl-pro): nút
# xuất dữ liệu. Đã đăng nhập thì nút Sign in gốc nhường chỗ cho ô tài khoản #hpl-tk (tên, hạng, lượt còn lại, Đăng xuất).
# Bảng còn khoá vẫn hiện, nút "Đăng nhập để mở khoá" của chúng dẫn tới /hpl/dang-nhap.
# Nút \u2728 "Tóm tắt bảng này" (.panel-summarize-btn) để hiện: hạng Pro bấm thì lời gọi đi qua Flask (xem DANG_NHAP), khách thì
# dẫn tới đăng nhập, hạng thấp hơn thì báo cần hạng Thân thiết.
# Lớp ais, liveTankers cần AISSTREAM_API_KEY; ucdpEvents cần UCDP_ACCESS_TOKEN; canadaRoads nạp không được dữ liệu.
# Lớp bản đồ không có dữ liệu trên bản tự chạy (nguồn cần khoá API hay dịch vụ trả phí mà trang chưa có; xem log seed-*.mjs:
# CLOUDFLARE_API_TOKEN cho gián đoạn internet, CDSE_* cho hoạt động công nghiệp NO2, WINDY_API_KEY cho webcam; khí hậu, gây nhiễu
# GPS, sự cố an ninh mạng và căn cứ quân sự nạp không được). Ẩn nút bật lớp để không có nút chết.
LOP_AN = ("bases",)  # ẩn hẳn: cần kho R2 riêng của bản gốc, không có khoá nào mở được
# Ẩn CÓ ĐIỀU KIỆN: mặc định ẩn, tự hiện khi dữ liệu đã có (nhập khoá bằng nhap-khoa.sh xong, không phải sửa mã). CHAN_NGOAI hỏi
# /api/health?compact=1 (công khai, liệt kê các khoá dữ liệu có vấn đề) và gắn lớp hpl-co-<cờ> lên <html>; cờ "ais" hỏi trạng thái
# nối AISStream. Mỗi cờ: (khoá health phải có dữ liệu, lớp bản đồ, ô).
CO_DIEU_KIEN = {
    "internet": (("outages",), ("outages",), ("internet-disruptions",)),           # CLOUDFLARE_API_TOKEN
    "khi-hau": (("climateAnomalies",), ("climate",), ("climate",)),                # Open-Meteo (không cần khoá, hay bị 429)
    "gps": (("gpsjam",), ("gpsJamming",), ()),                                     # Wingbits (trả phí)
    "an-ninh-mang": (("cyberIncidents",), ("cyberIncidents",), ()),
    "no2": (("no2Activity",), ("no2Activity",), ()),                               # CDSE_CLIENT_ID, CDSE_CLIENT_SECRET
    "webcam": (("webcams",), ("webcams",), ()),                                    # WINDY_API_KEY
    "ho-chua": (("reservoirLevels",), ("reservoirLevels",), ("reservoir-levels",)),  # nguồn NASA trả 403
    "xang": (("fuelPrices",), (), ("fuel-prices",)),                               # EIA_API_KEY
    "ucdp": (("ucdpEvents",), ("ucdpEvents",), ()),                                # UCDP_ACCESS_TOKEN
    "canada": (("canadaRoads",), ("canadaRoads",), ()),
    "aaii": (("aaiiSentiment",), (), ("aaii-sentiment",)),                         # aaii.com chặn IP
    "cot": (("cotPositioning",), (), ("cot-positioning",)),                        # CFTC chặn IP
    "ais": ((), ("ais", "liveTankers"), ()),                                       # AISSTREAM_API_KEY
}
CSS_DIEU_KIEN = ",".join(
    f"html:not(.hpl-co-{co}) " + bo_chon
    for co, (_, lop, o) in CO_DIEU_KIEN.items()
    for bo_chon in [f'.layer-toggle[data-layer="{l}"]' for l in lop] + [f'[data-panel="{x}"]' for x in o])
AN_DANG_NHAP = (".pro-banner,.pro-banner-slot,.mobile-panel-nav-chip-pro,.widget-pro-badge,.ai-widget-block-pro,"
                ".mcp-panel-block,.layer-toggle-locked,.framework-settings-btn--locked,a[href*=\"/pro#\"],a[href$=\"/pro\"],"
                "[data-panel=\"latest-brief\"],a[href*=\"worldmonitor.app\"],.site-footer-download-link,.mobile-menu-footer-links,"
                + ",".join(f'.layer-toggle[data-layer="{l}"]' for l in LOP_AN) + ",.cdp-follow-btn-host,.cdp-notify-link-host,html.hpl-dn .cdp-third-brief-banner,"
                "html:not(.hpl-dn) .analyst-floating-backdrop,html:not(.hpl-dn) .analyst-floating-window,"
                "html:not(.hpl-pro) .export-panel-container,"
                "[data-panel=\"consumer-prices\"],[data-panel=\"airline-intel\"],.us-row[data-settings-nav=\"notifications\"],"
                + CSS_DIEU_KIEN + ","
                "#cdp-section-factors[data-load-state=\"unavailable\"],#cdp-section-activity[data-load-state=\"unavailable\"],"
                "html.hpl-dn .auth-widget-mount,html.hpl-dn #mobileAuthFallback,html.hpl-dn #mobileAuthWidgetMount,html.hpl-dn .hpl-vao"
                "{display:none!important}\n"
                # Luật riêng cho bộ chọn mới (:has, :is): trình duyệt cũ không hiểu thì chỉ bỏ luật này, không kéo cả luật trên.
                ".dashboard-site-links-item:is([href$=\"/countries/\"],[href$=\"/chokepoints/\"],[href$=\"/crises/\"],"
                "[href$=\"/tools/\"],[href$=\"/accuracy/\"]),"
                ".us-group:has(.us-row[data-settings-nav=\"mcp-clients\"]),#cdp-section-history:has(.cdp-action-btn){display:none!important}")
TAI_KHOAN_CSS = """.hpl-vao{cursor:pointer}
@media(max-width:767px){#hpl-vao{display:none}}
@media(min-width:768px){#hpl-vao-dt{display:none}}
#hpl-tk,#hpl-tk-dt{display:none}
html.hpl-dn #hpl-tk{display:inline-flex;position:relative;flex:0 0 auto;margin-left:2px;font:12px/1.2 system-ui,sans-serif}
html.hpl-dn #hpl-tk-dt{display:flex;flex-wrap:wrap;align-items:center;gap:6px;font:13px/1.3 system-ui,sans-serif}
.hpl-tk-ten{font-weight:600}.hpl-tk-hang{opacity:.75}
.hpl-tk-ra{font:inherit;color:inherit;background:transparent;border:1px solid rgba(127,127,127,.5);border-radius:4px;padding:2px 6px;cursor:pointer}
.hpl-tk-av{width:28px;height:28px;padding:0;border-radius:50%;border:1px solid rgba(127,127,127,.6);background:rgba(127,127,127,.15);color:inherit;
font:600 13px/1 system-ui,sans-serif;cursor:pointer}
.hpl-tk-menu{display:none;position:absolute;right:0;top:100%;margin-top:4px;min-width:190px;max-width:80vw;z-index:2147483002;flex-direction:column;
align-items:flex-start;gap:6px;padding:10px;background:#1b1f1b;color:#fff;border:1px solid rgba(255,255,255,.2);border-radius:6px;box-shadow:0 4px 16px rgba(0,0,0,.5)}
#hpl-tk:hover .hpl-tk-menu,#hpl-tk:focus-within .hpl-tk-menu,#hpl-tk.mo .hpl-tk-menu{display:flex}
.hpl-tk-menu::before{content:"";position:absolute;left:0;right:0;top:-6px;height:6px}
@media(max-width:767px){html.hpl-dn #hpl-tk{display:none}}
/* Thanh trên co giãn: không ô nào đè ô nào ở mọi độ rộng. Bên trái được co (cắt gọn), bên phải xếp từ phải sang trái và
   ô tìm kiếm là ô co đầu tiên (chữ gợi ý cắt bằng dấu ba chấm, chỉ còn biểu tượng khi rất hẹp). */
.header{min-width:0}
.header-left{min-width:0;flex:0 1 auto}
.header-right{min-width:0;flex:1 1 0;justify-content:flex-end;flex-wrap:nowrap}
.header-right>*{flex:0 0 auto}
.header-right>.search-btn{flex:0 1 auto;min-width:32px;overflow:hidden}
.header-right>.search-btn .search-btn-placeholder{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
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
/* Đăng nhập xong /hpl/nhan luôn về "/": mở lại đúng chỗ đang xem (biến thể, bảng quốc gia) lúc rời trang khi chưa đăng nhập. */
try{var cu=JSON.parse(sessionStorage.getItem('hpl-ve')||'null');
 if(cu&&m){sessionStorage.removeItem('hpl-ve');
  if(location.pathname==='/'&&!location.search&&Date.now()-cu.t<6e5&&/^\?[\w%&=.,+:-]+$/.test(cu.u))location.replace('/'+cu.u)}
 window.addEventListener('pagehide',function(){if(!/(?:^|;\s*)hpl_tg_dn=/.test(document.cookie)&&location.search)
  sessionStorage.setItem('hpl-ve',JSON.stringify({u:location.search,t:Date.now()}))})}catch(x){}
var vi=(new URLSearchParams(location.search).get('lang')||localStorage.getItem('wm-locale-explicit')||'vi').indexOf('vi')===0;
var EN={'co-ban':'Basic','ban':'Friend','than-thiet':'Close friend','chu':'Owner'},st=null,go=window.fetch&&window.fetch.bind(window);
function bao(t){var b=document.getElementById('hpl-bao');if(!b){b=document.createElement('div');b.id='hpl-bao';b.setAttribute('role','status');document.body.appendChild(b)}
 b.textContent=t;b.classList.add('hien');clearTimeout(b._t);b._t=setTimeout(function(){b.classList.remove('hien')},6000)}
document.addEventListener('click',function(e){var tk=document.getElementById('hpl-tk');
 if(tk&&tk.contains&&!tk.contains(e.target))tk.classList.remove('mo');
 var td=e.target&&e.target.closest&&e.target.closest('.hpl-td-cta');
 if(td){e.preventDefault();e.stopImmediatePropagation();bam(td);return}
 var wa=!window.hplAnalyst&&e.target&&e.target.closest&&e.target.closest('.analyst-hud-dock,.analyst-mobile-strip');
 if(wa&&!e.target.closest('.analyst-hud-tuck')){e.preventDefault();e.stopImmediatePropagation();location.href='/hpl/dang-nhap';return}
 var tt=e.target&&e.target.closest&&e.target.closest('.panel-summarize-btn');
 if(tt){if(d.classList.contains('hpl-pro')){nutTT=Date.now();return}
  e.preventDefault();e.stopImmediatePropagation();
  if(window.hplAnalyst)bao(vi?'Tóm tắt bằng AI dành cho hạng Thân thiết trở lên.':'AI summaries need the Close friend tier or higher.');
  else location.href='/hpl/dang-nhap';return}
 var t=e.target&&e.target.closest&&e.target.closest('.auth-signin-btn,#mobileAuthFallback,.panel-locked-cta,.tab-cap-notice-cta');
 if(!t)return;e.preventDefault();e.stopImmediatePropagation();
 if((t.classList.contains('panel-locked-cta')||t.classList.contains('tab-cap-notice-cta'))&&window.hplAnalyst){bao(vi?'Bảng này dành cho hạng Thân thiết trở lên.':'This panel needs the Close friend tier or higher.');return}
 location.href='/hpl/dang-nhap'},true);
/* Chỉ lời gọi tóm tắt ngay sau khi bấm nút mới gắn X-HPL-Tom-Tat (Flask mới tính lượt và gọi mô hình). */
var nutTT=0;
if(go)window.fetch=function(a,b){var u=typeof a==='string'?a:(a&&a.url)||String(a||'');
 if(nutTT&&/\/api\/news\/v1\/summarize-article(\?|$)/.test(u)&&Date.now()-nutTT<8000&&/"mode":"(brief|analysis)"/.test(String(b&&b.body))){
  nutTT=0;var h=new Headers(b.headers||{});h.set('X-HPL-Tom-Tat','1');
  return go(a,Object.assign({},b,{headers:h})).then(function(r){if(r&&!r.ok)r.clone().json().then(function(j){if(j&&j.loi)bao(vi?j.loi:'Summary unavailable ('+r.status+').')}).catch(function(){});return r})}
 var p=go(a,b);
 if(u.indexOf('/api/chat-analyst')<0)return p;
 return p.then(function(r){if(r&&(r.status===429||r.status===401||r.status===503))r.clone().json().then(function(j){if(j&&j.loi)bao(vi?j.loi:(r.status===429?'Daily WM Analyst limit reached.':'Please sign in again.'))}).catch(function(){});return r})};
var GC={'email':['Bản tin tuần gửi qua email','Weekly brief sent by email'],'telegram':['Bản tin tuần gửi qua Telegram','Weekly brief sent by Telegram'],
 'cho-bat-email':['Sẽ gửi khi bật email (hoặc nối Telegram ở trang Tài khoản)','Will be sent once email is enabled (or link Telegram in Account)'],
 'tat':['Thông báo đang tắt ở trang Tài khoản','Notifications are off in Account']};
function ma(){var h=document.querySelector('.cdp-follow-btn-host[data-country]');return h&&h.dataset.country}
function theo(c){return !!(st&&st.dang_nhap&&st.theo_doi&&st.theo_doi.indexOf(c)>=0)}
function ghichu(c){var k=(st&&st.dang_nhap&&GC[st.kenh_tin])||null;return k?k[vi?0:1]:(vi?'Bản tin tuần qua email':'Weekly updates by email')}
function bar(b){var c=ma();if(!c)return;var cta=b.querySelector('[data-soft-wall-action="cta"]'),me=b.querySelector('.wm-follow-prompt-meta'),tg=b.querySelector('.wm-follow-prompt-tag'),nm=b.querySelector('.wm-follow-prompt-name'),t=theo(c);
 if(!cta)return;cta.classList.add('hpl-td-cta');
 var n=t?(vi?'Bỏ theo dõi':'Unfollow'):(vi?'Theo dõi':'Follow');if(cta.textContent!==n)cta.textContent=n;
 var ar=(vi?(t?'Bỏ theo dõi ':'Theo dõi '):(t?'Unfollow ':'Follow '))+(nm?nm.textContent:c);if(cta.getAttribute('aria-label')!==ar)cta.setAttribute('aria-label',ar);
 if(me){var g=ghichu(c);if(t)g=(vi?'Đang theo dõi · ':'Following · ')+g;if(me.textContent!==g)me.textContent=g}
 if(tg){var f=vi?'Miễn phí':'Free';if(tg.textContent!==f)tg.textContent=f}}
function veTD(){document.querySelectorAll('.cdp-follow-capture-bar').forEach(bar)}
function bam(b){var c=ma();if(!c||!go)return;
 if(!(st&&st.dang_nhap)){try{sessionStorage.setItem('hpl-theo-doi-cho',c)}catch(x){}location.href='/hpl/dang-nhap';return}
 doiTD(c,!theo(c),(b.parentNode&&b.parentNode.querySelector('.wm-follow-prompt-name')||{}).textContent||c)}
function doiTD(c,t,ten){go('/hpl/theo-doi',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-HPL-CSRF':(st&&st.csrf)||''},body:JSON.stringify({nuoc:c,theo:t})})
 .then(function(r){return r.json().then(function(j){return{r:r,j:j}})}).then(function(x){
  if(x.r.ok&&x.j.ok){st.theo_doi=x.j.theo_doi;st.kenh_tin=x.j.kenh_tin;veTD();
   bao((t?(vi?'Đã theo dõi ':'Following '):(vi?'Đã bỏ theo dõi ':'Unfollowed '))+ten+(t?'. '+ghichu(c):''))}
  else bao((vi&&x.j&&x.j.loi)||(vi?'Chưa theo dõi được, thử lại sau.':'Could not update follow, try again later.'))}).catch(function(){bao(vi?'Chưa theo dõi được, thử lại sau.':'Could not update follow, try again later.')})}
function chayTD(){var cho=null;try{cho=sessionStorage.getItem('hpl-theo-doi-cho')}catch(x){}
 if(cho&&st&&st.dang_nhap){try{sessionStorage.removeItem('hpl-theo-doi-cho')}catch(x){}if(/^[A-Z]{2}$/.test(cho)&&!theo(cho))doiTD(cho,true,cho)}}
var hen=0;function quet(){if(hen)return;hen=1;(window.requestAnimationFrame||setTimeout)(function(){hen=0;veTD()})}
function theoDoi(){if(window.MutationObserver&&document.body)new MutationObserver(quet).observe(document.body,{childList:true,subtree:true});veTD()}
function ra(){go('/hpl/dang-xuat',{method:'POST',credentials:'same-origin',headers:{'X-HPL-CSRF':(st&&st.csrf)||''}}).catch(function(){}).then(function(){location.reload()})}
function o(s,gon){var c=document.createElement('span'),a=document.createElement('span'),h=document.createElement('span'),x=document.createElement('button');
 var l=s.con_luot===null?(vi?'không giới hạn lượt':'unlimited'):(vi?'còn '+s.con_luot+'/'+s.luot_ngay+' lượt Analyst':s.con_luot+'/'+s.luot_ngay+' Analyst left');
 a.className='hpl-tk-ten';a.textContent=s.ten;h.className='hpl-tk-hang';h.textContent=(vi?s.ten_hang:(EN[s.hang]||s.hang))+' · '+l;
 x.type='button';x.className='hpl-tk-ra';x.textContent=vi?'Đăng xuất':'Sign out';x.addEventListener('click',ra);
 if(!gon){c.appendChild(a);c.appendChild(h);c.appendChild(x);return c}
 var v=document.createElement('button'),mn=document.createElement('span'),ch=Array.from(s.ten||'?')[0]||'?';
 v.type='button';v.className='hpl-tk-av';v.textContent=ch.toUpperCase();v.setAttribute('aria-haspopup','true');v.setAttribute('aria-expanded','false');
 v.setAttribute('aria-label',s.ten+', '+h.textContent);v.title=s.ten+' · '+h.textContent;
 mn.className='hpl-tk-menu';mn.appendChild(a);mn.appendChild(h);mn.appendChild(x);
 v.addEventListener('click',function(e){e.stopPropagation();var on=!c.classList.contains('mo');c.classList.toggle('mo',on);v.setAttribute('aria-expanded',on?'true':'false')});
 c.addEventListener('keydown',function(e){if(e.key==='Escape'){c.classList.remove('mo');v.setAttribute('aria-expanded','false');v.focus()}});
 c.appendChild(v);c.appendChild(mn);return c}
function gan(s){var w=document.getElementById('authWidgetMount'),mb=document.querySelector('.mobile-menu-account');
 if(w&&!document.getElementById('hpl-tk')){var c=o(s,true);c.id='hpl-tk';w.parentNode.insertBefore(c,w.nextSibling)}
 if(mb&&!document.getElementById('hpl-tk-dt')){var c2=o(s,false);c2.id='hpl-tk-dt';mb.appendChild(c2)}
 return !!(w&&mb)}
function vao(){var w=document.getElementById('authWidgetMount'),mb=document.querySelector('.mobile-menu-account'),ten=vi?'Đăng nhập':'Sign in';
 if(w&&!document.getElementById('hpl-vao')){var b=document.createElement('button');b.id='hpl-vao';b.type='button';b.className='auth-signin-btn hpl-vao';b.textContent=ten;w.parentNode.insertBefore(b,w.nextSibling)}
 if(mb&&!document.getElementById('hpl-vao-dt')){var b2=document.createElement('button');b2.id='hpl-vao-dt';b2.type='button';b2.className='mobile-auth-fallback auth-signin-btn hpl-vao';b2.textContent=ten;mb.appendChild(b2)}
 return !!(w&&mb)}
function can(f){if(!f()){var mo=new MutationObserver(function(){if(f())mo.disconnect()});mo.observe(document.body,{childList:true,subtree:true});setTimeout(function(){mo.disconnect()},30000)}}
function ve(s){st=s;veTD();chayTD();if(!s||!s.dang_nhap){window.hplAnalyst=false;d.classList.remove('hpl-dn');d.classList.remove('hpl-pro');can(vao);return}
 window.hplAnalyst=true;d.classList.add('hpl-dn');d.classList.toggle('hpl-pro',!!s.pro);
 can(function(){return gan(s)})}
function bat(){theoDoi();if(!m){can(vao);return}if(!go)return;go('/hpl/toi',{credentials:'same-origin',cache:'no-store'}).then(function(r){return r.ok?r.json():null}).then(ve).catch(function(){})}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',bat);else bat();
}catch(e){}})();"""

# Ba việc với lời gọi ra ngoài (3: lớp bản đồ đã ẩn trả rỗng ngay trong trình duyệt, khỏi gọi API chưa có nguồn: RONG bên dưới).
# Ô và lớp thiếu nguồn: ẩn hẳn (consumer-prices cần dịch vụ consumer-prices-core riêng; airline-intel cần AviationStack, ICAO trả phí;
# tab Thông báo cần tài khoản Clerk) hoặc ẩn có điều kiện (CO_DIEU_KIEN ở trên). Lời gọi của lớp đang ẩn được trả rỗng.
# Thẻ bản tin quốc gia hỏng vì thiếu khoá (xem nhap-khoa.sh): điểm 5 yếu tố (cần USDA_FAS_PSD_API_KEY cho trụ cột lương thực),
# Hoạt động công nghiệp (CDSE_*), Lịch sử hằng ngày (cùng nguồn điểm phục hồi). Chỉ ẩn khi đang lỗi, có khoá rồi thì tự hiện lại.
# Hai lời gọi ra ngoài của bản gốc mà trang này không có: (1) gói đo lượt xem của Vercel (/_vercel/insights/script.js, máy chủ trả
# HTML nên trình duyệt báo "Unexpected token <"): chặn bằng cách đổi src của thẻ script đó thành rỗng; (2) tệp ghi đè ranh giới
# nước ở maps.worldmonitor.app (chặn CORS, bản gốc rơi về dữ liệu có sẵn): đổi sang bản sao cùng tệp ở /data/ của trang này.
CHAN_NGOAI = r"""(function(){try{
var d=Object.getOwnPropertyDescriptor(HTMLScriptElement.prototype,'src');
if(d&&d.set)Object.defineProperty(HTMLScriptElement.prototype,'src',{configurable:true,enumerable:d.enumerable,get:d.get,
 set:function(v){d.set.call(this,String(v).indexOf('/_vercel/insights')>=0?'data:text/javascript,':v)}});
var go=window.fetch&&window.fetch.bind(window);
/* Ẩn có điều kiện: áp cờ của lần trước ngay (khỏi nháy), rồi hỏi lại trong nền và nhớ cho lần sau. */
var CO=__CO__,co={};try{co=JSON.parse(localStorage.getItem('hpl-co2'))||{}}catch(x){}
function dat(f,v){co[f]=v;var d=document.documentElement;if(d)d.classList.toggle('hpl-co-'+f,v);try{localStorage.setItem('hpl-co2',JSON.stringify(co))}catch(x){}}
for(var f in co)if(co[f]&&document.documentElement)document.documentElement.classList.add('hpl-co-'+f);
/* 503 "REFRESH_PENDING" (đang tính lại) không có danh sách lỗi: không được hiểu là mọi nguồn đều tốt. Hỏi lại tối đa 3 lần. */
function khoe(lan){go('/api/health?compact=1').then(function(r){return r.json().then(function(j){
  if(!j||typeof j.status!=='string')return;if(!r.ok||j.status==='REFRESH_PENDING'){if(lan<3)setTimeout(function(){khoe(lan+1)},5000);return}
  var p=j.problems||{};for(var f in CO)if(CO[f].length)dat(f,CO[f].every(function(k){return !p[k]||p[k].records>0}))})}).catch(function(){})}
function hoi(){
 khoe(0);
 /* Đường này cần phiên khách mà app gắn vào window.fetch, nên gọi window.fetch lúc này chứ không dùng bản gốc. */
 window.fetch('/api/maritime/v1/get-vessel-snapshot').then(function(r){return r.ok?r.json():null}).then(function(j){
  var t=j&&j.snapshot&&j.snapshot.status;if(t)dat('ais',!!(t.connected||t.vessels>0))}).catch(function(){})}
if(typeof window!=='undefined'&&window.addEventListener)window.addEventListener('load',function(){setTimeout(hoi,4000)});
var RONG=[[/\/api\/infrastructure\/v1\/list-internet-outages(\?|$)/,{outages:[],fetchedAt:0},'internet'],
 [/\/api\/infrastructure\/v1\/list-internet-traffic-anomalies(\?|$)/,{anomalies:[],totalCount:0},'internet'],
 [/\/api\/infrastructure\/v1\/list-internet-ddos-attacks(\?|$)/,{protocol:[],vector:[],dateRangeStart:'',dateRangeEnd:'',topTargetLocations:[],topLayer7TargetLocations:[]},'internet'],
 [/\/api\/climate\/v1\/list-climate-anomalies(\?|$)/,{anomalies:[]},'khi-hau'],
 [/\/api\/gpsjam(\?|$)/,{fetchedAt:'',source:'',stats:{totalHexes:0,highCount:0,mediumCount:0},hexes:[]},'gps']];
if(go)window.fetch=function(a,b){var u=typeof a==='string'?a:(a&&a.url)||'';
 for(var i=0;i<RONG.length;i++)if(!co[RONG[i][2]]&&RONG[i][0].test(u))return Promise.resolve(new Response(JSON.stringify(RONG[i][1]),{status:200,headers:{'Content-Type':'application/json'}}));
 if(/^https:\/\/maps\.worldmonitor\.app\/country-boundary-overrides\.geojson/.test(u))return go('/data/country-boundary-overrides.geojson',b);return go(a,b)};
}catch(e){}})();"""

def chan_ngoai():
    return CHAN_NGOAI.replace("__CO__", json.dumps({co: list(khoa) for co, (khoa, _, _) in CO_DIEU_KIEN.items()}))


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
    "Summary": "Tóm tắt", "Full brief": "Bản tin đầy đủ", "Overview": "Tổng quan", "All sections": "Tất cả mục",
    "Create story": "Tạo bài kể chuyện", "Read the full brief and sources ↗": "Đọc bản tin đầy đủ và nguồn ↗",
    # Lời mời đăng nhập ở lần mở bản tin quốc gia thứ ba, và phần Tín hiệu theo quốc gia.
    "Sign In": "Đăng nhập", "Sign in free": "Đăng nhập miễn phí", "Sign in free to save your watched countries.": "Đăng nhập miễn phí để lưu các nước đang theo dõi.",
    "Source coverage unavailable. Source observations unavailable.": "Nguồn chưa phủ, chưa có quan sát.",
    "Live AIS observations unavailable. Current source coverage excludes AIS.": "Chưa có dữ liệu AIS trực tiếp. Nguồn hiện tại không gồm AIS.",
    "USNI fleet roster unavailable.": "Chưa có danh sách hạm đội của USNI.",
    # Cài đặt
    "Market watchlist": "Danh sách theo dõi thị trường", "Customize market watchlist": "Tuỳ chỉnh danh sách theo dõi thị trường",
    "Choose the built-in market universe by region, then add searchable\n        company tickers below. Searchable additions stay visible and removable,\n        and lead Premium Stock Analysis, Backtesting and Daily Market Brief.":
        "Chọn nhóm mã có sẵn theo khu vực, rồi thêm mã công ty ở dưới. Mã tự thêm luôn hiện, xoá được, và được ưu tiên trong Phân tích cổ phiếu, Kiểm thử ngược và Bản tin thị trường.",
    "Built-in catalog": "Danh mục có sẵn", "US Markets": "Thị trường Mỹ", "India": "Ấn Độ", "GCC / Middle East": "Vùng Vịnh / Trung Đông",
    "Americas (ex-US)": "Châu Mỹ (trừ Mỹ)", "Search built-in market catalog": "Tìm trong danh mục có sẵn",
    "Stock Index": "Chỉ số chứng khoán", "Weekly Momentum": "Đà trong tuần", "Market Service": "Dịch vụ thị trường",
    "observed": "có quan sát", "partial": "một phần", "imputed": "ước tính", "no data": "không có dữ liệu",
    "Fresh (within 1.5x cadence)": "Mới (trong 1,5 lần chu kỳ)", "Aging (1.5 to 3x cadence)": "Đang cũ (1,5 đến 3 lần chu kỳ)",
    "Stale (beyond 3x cadence)": "Đã cũ (quá 3 lần chu kỳ)",
    "Stable absence: country is not in source because the phenomenon is not happening": "Vắng ổn định: quốc gia không có trong nguồn vì hiện tượng không xảy ra",
    "Unmonitored: source is curated and absence is ambiguous": "Không theo dõi: nguồn chọn lọc nên việc vắng mặt chưa nói lên điều gì",
    "Composite resilience score from 21 active dimensions across 6 domains (economic, infrastructure, energy, social & governance, health & food, recovery). The current methodology groups scores into 3 pillars (structural readiness, live shock exposure, recovery capacity); pillar detail appears when the data response includes it. Weights sum to 1.00; recovery carries the largest single-domain weight (0.25).":
        "Điểm phục hồi tổng hợp từ 21 chiều thuộc 6 lĩnh vực (kinh tế, hạ tầng, năng lượng, xã hội và quản trị, y tế và lương thực, phục hồi). Cách tính hiện tại gom thành 3 trụ cột (sẵn sàng về cơ cấu, phơi nhiễm cú sốc, khả năng phục hồi); chi tiết trụ cột hiện khi dữ liệu có. Tổng trọng số là 1,00; phục hồi nặng nhất (0,25).",
    "Per-dimension data coverage. Hover a cell for the coverage percentage and observation provenance.":
        "Độ phủ dữ liệu theo từng chiều. Rê chuột vào ô để xem phần trăm phủ và nguồn gốc quan sát.",
    "Article severity: how serious the event is. Independent of source tier.": "Mức nghiêm trọng của bài: sự việc nặng tới đâu. Không phụ thuộc hạng nguồn.",
    "Provenance not yet reviewed \u2014 do not treat as independent journalism": "Chưa duyệt nguồn gốc, đừng coi là báo chí độc lập",
    "Move map to the right side": "Đưa bản đồ sang bên phải", "Move map to the left side": "Đưa bản đồ sang bên trái",
    "Fullscreen": "Toàn màn hình", "Exit fullscreen": "Thoát toàn màn hình",
    "Panel text size": "Cỡ chữ trong ô", "Sets panel text globally. A panel-specific value replaces this setting.":
        "Cỡ chữ chung cho mọi ô. Ô nào đặt riêng thì dùng giá trị của ô đó.",
    # Vĩ mô, độ rộng thị trường, tương quan, tồn kho dầu
    "Macro indicators": "Chỉ báo vĩ mô", "Consumer price inflation (annual)": "Lạm phát giá tiêu dùng (theo năm)",
    "Unemployment": "Thất nghiệp", "Economic output (billions)": "Sản lượng kinh tế (tỷ)", "Fed Funds Rate": "Lãi suất Fed",
    "Stocks above 20-day moving average (%)": "Cổ phiếu trên trung bình 20 ngày (%)",
    "Stocks above 50-day moving average (%)": "Cổ phiếu trên trung bình 50 ngày (%)",
    "Stocks above 200-day moving average (%)": "Cổ phiếu trên trung bình 200 ngày (%)",
    "Percentage of S&P 500 stocks trading above their 20, 50, and 200-day simple moving averages. A measure of market participation and internal strength.":
        "Tỷ lệ cổ phiếu S&P 500 đang trên đường trung bình 20, 50 và 200 ngày. Đo độ lan toả và sức mạnh bên trong của thị trường.",
    "Exploratory Pearson correlation between persisted GDELT topic volume and hourly market returns. The chart shows news volume and price on separate axes. Correlation and lead/lag do not establish causation.":
        "Tương quan Pearson thăm dò giữa lượng tin theo chủ đề (GDELT) và lợi suất thị trường theo giờ. Biểu đồ vẽ lượng tin và giá trên hai trục riêng. Tương quan hay độ sớm muộn không chứng minh được nhân quả.",
    "EU Gas Storage Fill": "Mức đầy kho khí EU",
    # Biến thể Năng lượng
    "All events": "Mọi sự kiện", "Ongoing only": "Chỉ việc đang diễn ra",
    "Oil Leaving the Gulf (mb/d)": "Dầu rời Vịnh (triệu thùng/ngày)", "Through Strait": "Qua eo biển", "vs pre-war": "so trước chiến sự",
    "Curated log of disruption events affecting oil & gas pipelines and storage facilities \u2014 sabotage, sanctions, maintenance, mechanical, weather, war, commercial. Each event ties back to a seeded asset; click a row to jump to the pipeline / storage panel with that event highlighted. See /docs/methodology/disruptions for the schema.":
        "Nhật ký chọn lọc các sự cố ảnh hưởng đường ống và kho dầu khí: phá hoại, trừng phạt, bảo trì, hỏng hóc, thời tiết, chiến sự, thương mại. Bấm một dòng để mở đường ống hay kho liên quan.",
    "Global fuel-shortage alert registry (petrol, diesel, jet, heating oil). Severity (confirmed / watch) is hand-curated against a documented evidence contract, with 7-day demotion and 14-day expiry applied by the daily seeder \u2014 see /docs/methodology/shortages for the methodology.":
        "Sổ cảnh báo thiếu nhiên liệu toàn cầu (xăng, dầu diesel, nhiên liệu bay, dầu sưởi). Mức độ (đã xác nhận, đang theo dõi) được chọn lọc thủ công theo bằng chứng; sau 7 ngày thì hạ mức, sau 14 ngày thì hết hạn.",
    "Consolidated executive view: Strait of Hormuz vessel status, EU gas storage fill, Brent crude price + 1-day change, active disruption count, data freshness, and a configurable crisis-day counter. Each tile renders independently; one source failing does not block the others.":
        "Tổng quan nhanh: tàu qua eo Hormuz, mức đầy kho khí EU, giá dầu Brent và thay đổi 1 ngày, số gián đoạn đang diễn ra, độ mới của dữ liệu và số ngày khủng hoảng. Mỗi ô hiện độc lập, một nguồn lỗi không ảnh hưởng ô khác.",
    "Curated registry of critical oil and gas pipelines. Public badge is derived from evidence (operator statements, sanction refs, commercial state, physical signals) \u2014 see /docs/methodology/pipelines for the classifier spec.":
        "Danh mục chọn lọc các đường ống dầu khí quan trọng. Nhãn trạng thái suy ra từ bằng chứng: công bố của đơn vị vận hành, trừng phạt, tình trạng thương mại, tín hiệu thực địa.",
    "Curated registry of strategic storage assets \u2014 underground gas storage, strategic petroleum reserves, LNG terminals, crude tank farms. Public badge is derived from evidence (operator statements, sanction refs, commercial state, physical signals) \u2014 see /docs/methodology/storage for the classifier spec.":
        "Danh mục chọn lọc các kho chiến lược: kho khí ngầm, dự trữ dầu chiến lược, cảng LNG, bồn chứa dầu thô. Nhãn trạng thái suy ra từ bằng chứng: công bố của đơn vị vận hành, trừng phạt, tình trạng thương mại, tín hiệu thực địa.",
}
# Tên ô (bảng) viết thẳng trong mã gốc (tiêu đề đặt trong từng lớp Panel, hay tên cấu hình biến thể không có khoá trong gói
# tiếng Việt): bản gốc hiện nguyên tiếng Anh. Khoá là chữ gốc, so trọn chuỗi như DICH_THEM. Chữ có sẵn bản dịch ở gói tiếng
# Việt thì không bao giờ khớp (đã là tiếng Việt), nên thêm vào đây vô hại.
TEN_O = {
    "24/7 Positioning": "Vị thế giao dịch 24/7", "AAII Sentiment": "Tâm lý nhà đầu tư AAII",
    "AI Commodity Insights": "Phân tích hàng hoá (AI)", "AI Energy Insights": "Phân tích năng lượng (AI)",
    "AI Forecasts": "Dự báo AI", "AI Insights": "Phân tích AI", "AI Market Implications": "Tác động thị trường (AI)",
    "AI Market Insights": "Phân tích thị trường (AI)", "AI Policy & Regulation": "Chính sách và quy định về AI",
    "AI Regulation Dashboard": "Bảng quy định về AI", "AI Strategic Posture": "Thế trận chiến lược (AI)",
    "AI Tokens": "Token AI", "AI/ML": "AI và học máy", "AI/ML News": "Tin AI và học máy",
    "Accelerators & Demo Days": "Vườn ươm và ngày trình diễn", "Africa": "Châu Phi", "Airline Intelligence": "Tình báo hàng không",
    "Alt Tokens": "Token altcoin", "Asia-Pacific": "Châu Á Thái Bình Dương", "BTC ETF Tracker": "Theo dõi ETF Bitcoin",
    "Backtesting": "Kiểm thử ngược", "Base Metals": "Kim loại cơ bản", "Big Mac Index": "Chỉ số Big Mac",
    "Central Bank Watch": "Theo dõi ngân hàng trung ương", "China Activity Nowcast": "Dự báo nhanh hoạt động Trung Quốc",
    "China Logistics Corridors": "Hành lang logistics Trung Quốc", "Chokepoint Status": "Tình trạng điểm nghẽn hàng hải",
    "Chokepoints & Routes": "Điểm nghẽn và tuyến đường", "Climate & Weather Impact": "Tác động khí hậu và thời tiết",
    "Climate Anomalies": "Bất thường khí hậu", "Climate News": "Tin khí hậu", "Cloud & Infrastructure": "Đám mây và hạ tầng",
    "Commodities News": "Tin hàng hoá", "Commodity Headlines": "Tin hàng hoá nổi bật", "Commodity Map": "Bản đồ hàng hoá",
    "Commodity Markets": "Thị trường hàng hoá", "Commodity News": "Tin hàng hoá", "Commodity Predictions": "Dự đoán hàng hoá",
    "Consumer Prices": "Giá tiêu dùng", "Country Instability": "Bất ổn quốc gia", "Critical Minerals": "Khoáng sản trọng yếu",
    "Cross-Source Signals": "Tín hiệu đa nguồn", "Crypto & Digital Assets": "Crypto và tài sản số", "Crypto News": "Tin crypto",
    "Crypto Sectors": "Nhóm ngành crypto", "Cybersecurity": "An ninh mạng", "Daily Market Brief": "Bản tin thị trường hằng ngày",
    "DeFi Tokens": "Token DeFi", "Deduct Situation": "Diễn biến suy luận", "Derivatives & Options": "Phái sinh và quyền chọn",
    "Developer Community": "Cộng đồng lập trình viên", "Disaster Cascade": "Thiên tai lan truyền",
    "Disease Outbreaks": "Dịch bệnh", "Earnings Calendar": "Lịch báo cáo lợi nhuận", "Economic Calendar": "Lịch kinh tế",
    "Economic News": "Tin kinh tế", "Economic Warfare": "Chiến tranh kinh tế", "Energy & Resources": "Năng lượng và tài nguyên",
    "Energy Atlas Map": "Bản đồ năng lượng", "Energy Complex": "Tổ hợp năng lượng",
    "Energy Crisis Policy Tracker": "Theo dõi chính sách khủng hoảng năng lượng", "Energy Crisis Tracker": "Theo dõi khủng hoảng năng lượng",
    "Energy Disruptions Log": "Nhật ký gián đoạn năng lượng", "Energy Headlines": "Tin năng lượng nổi bật",
    "Energy Markets": "Thị trường năng lượng", "Energy Markets News": "Tin thị trường năng lượng", "Escalation Monitor": "Theo dõi leo thang",
    "Europe": "Châu Âu", "FAO Food Price Index": "Chỉ số giá lương thực FAO", "FX Rates": "Tỉ giá", "Fear & Greed": "Sợ hãi và tham lam",
    "Financial": "Tài chính", "Financial News": "Tin tài chính", "Financial Regulation": "Quy định tài chính",
    "Financial Stress": "Căng thẳng tài chính", "Fintech & Trading Tech": "Fintech và công nghệ giao dịch", "Fires": "Cháy rừng",
    "Fixed Income": "Thu nhập cố định", "Force Posture": "Thế trận lực lượng", "Forex & Currencies": "Ngoại hối và tiền tệ",
    "Fuel Prices": "Giá nhiên liệu", "Funding & VC": "Gọi vốn và quỹ đầu tư mạo hiểm", "GCC Business News": "Tin kinh doanh vùng Vịnh",
    "GCC Energy Investments": "Đầu tư năng lượng vùng Vịnh", "GCC Investments": "Đầu tư vùng Vịnh",
    "GCC Resource Investments": "Đầu tư tài nguyên vùng Vịnh", "Geopolitical Hubs": "Điểm nóng địa chính trị",
    "GitHub Trending": "GitHub đang thịnh hành", "Global Energy Risk Overview": "Tổng quan rủi ro năng lượng toàn cầu",
    "Global Fuel Shortage Registry": "Sổ thiếu hụt nhiên liệu toàn cầu", "Global Map": "Bản đồ thế giới",
    "Global Markets Map": "Bản đồ thị trường toàn cầu", "Global Procurement": "Mua sắm toàn cầu",
    "Global Startup News": "Tin khởi nghiệp toàn cầu", "Global Tech Map": "Bản đồ công nghệ toàn cầu", "Gold & Silver": "Vàng và bạc",
    "Gold Intelligence": "Tình báo vàng", "Government": "Chính phủ", "Grocery Index": "Chỉ số giá hàng tạp hoá",
    "Gulf & OPEC Economies": "Kinh tế vùng Vịnh và OPEC", "Gulf Economies": "Kinh tế vùng Vịnh",
    "Hedge Funds & PE": "Quỹ phòng hộ và cổ phần tư nhân", "Hormuz Trade Tracker": "Theo dõi thương mại Hormuz",
    "Hot Tech Hubs": "Trung tâm công nghệ nóng", "IPO & SPAC": "IPO và SPAC", "IPOs, Earnings & M&A": "IPO, lợi nhuận và M&A",
    "Infrastructure Cascade": "Sự cố hạ tầng lan truyền", "Intel Feed": "Dòng tin tình báo", "Internet Disruptions": "Gián đoạn internet",
    "Investigation War Room": "Phòng điều tra", "Israel Sirens": "Còi báo động Israel", "Latin America": "Châu Mỹ Latinh",
    "Layoffs Tracker": "Theo dõi sa thải", "Liquidity Shifts": "Biến động thanh khoản", "Live Intelligence": "Tình báo trực tiếp",
    "Live Markets": "Thị trường trực tiếp", "Live Metals & Materials": "Kim loại và nguyên liệu trực tiếp", "Live News": "Tin trực tiếp",
    "Live Webcams": "Webcam trực tiếp", "Macro Indicators": "Chỉ báo vĩ mô", "Macro Stress": "Căng thẳng vĩ mô",
    "Market Analysis": "Phân tích thị trường", "Market Breadth": "Độ rộng thị trường", "Market Headlines": "Tin thị trường nổi bật",
    "Market Regime": "Trạng thái thị trường", "Markets": "Thị trường", "Markets News": "Tin thị trường",
    "Media Perspective": "Góc nhìn truyền thông", "Metals & Materials": "Kim loại và nguyên liệu", "Middle East": "Trung Đông",
    "Mining Companies": "Công ty khai khoáng", "Mining News": "Tin khai khoáng", "My Monitors": "Từ khoá theo dõi của tôi",
    "National Debt Clock": "Đồng hồ nợ quốc gia", "News ↔ Markets": "Tin tức và thị trường", "Oil & Gas Inventories": "Tồn kho dầu khí",
    "Oil & Gas Pipeline Status": "Tình trạng đường ống dầu khí", "Oil Inventories": "Tồn kho dầu", "Population Exposure": "Dân số chịu ảnh hưởng",
    "Predictions": "Dự đoán", "Premium Backtesting": "Kiểm thử ngược (cao cấp)", "Premium Stock Analysis": "Phân tích cổ phiếu (cao cấp)",
    "R&D Signal": "Tín hiệu R&D", "Radiation Watch": "Theo dõi phóng xạ", "Regional Intelligence": "Tình báo khu vực",
    "Regulation & Policy": "Quy định và chính sách", "Retail Fuel Prices": "Giá xăng dầu bán lẻ",
    "SEC Material Events": "Sự kiện trọng yếu của SEC", "Sanctions Pressure": "Áp lực trừng phạt", "Science": "Khoa học",
    "Sector Heatmap": "Nhiệt đồ ngành", "Security Advisories": "Cảnh báo an ninh", "Semiconductors & Hardware": "Bán dẫn và phần cứng",
    "Service Status": "Tình trạng dịch vụ", "Social Velocity": "Tốc độ lan truyền mạng xã hội", "Stablecoins": "Stablecoin",
    "Startups & VC": "Khởi nghiệp và đầu tư mạo hiểm", "Stock Analysis": "Phân tích cổ phiếu",
    "Strait of Hormuz Tracker": "Theo dõi eo biển Hormuz", "Strategic Risk Overview": "Tổng quan rủi ro chiến lược",
    "Strategic Storage Atlas": "Bản đồ kho dự trữ chiến lược", "Strategic Water Levels": "Mực nước chiến lược",
    "Supply Chain": "Chuỗi cung ứng", "Supply Chain & Logistics": "Chuỗi cung ứng và logistics", "Tech Events": "Sự kiện công nghệ",
    "Tech Headlines": "Tin công nghệ nổi bật", "Tech Predictions": "Dự đoán công nghệ", "Tech Readiness Index": "Chỉ số sẵn sàng công nghệ",
    "Tech Stocks": "Cổ phiếu công nghệ", "Technology": "Công nghệ", "Telegram Intel": "Tin từ Telegram", "Thermal Escalation": "Leo thang nhiệt",
    "Think Tanks": "Viện nghiên cứu", "Threat Timeline": "Dòng thời gian mối đe doạ", "Toronto Safety": "An toàn Toronto",
    "Trade Policy": "Chính sách thương mại", "UCDP Conflict Events": "Sự kiện xung đột UCDP", "UKMTO Incidents": "Sự cố hàng hải UKMTO",
    "UNHCR Displacement": "Di dời dân của UNHCR", "US States Grid Disruption Clock": "Đồng hồ mất điện các bang Mỹ",
    "Ukraine Sirens": "Còi báo động Ukraine", "Unicorn Tracker": "Theo dõi kỳ lân", "United States": "Hoa Kỳ",
    "VC Insights & Essays": "Nhận định đầu tư mạo hiểm", "WSB Ticker Scanner": "Quét mã cổ phiếu WSB", "Windy Live Webcam": "Webcam Windy",
    "World Clock": "Đồng hồ thế giới", "World News": "Tin thế giới", "X News Accounts": "Tài khoản tin trên X",
    "Yield Curve": "Đường cong lợi suất", "Yield Curve & Rates": "Đường cong lợi suất và lãi suất",
    "CFTC COT Positioning": "Vị thế COT của CFTC", "COT Positioning": "Vị thế COT",
}
# Khung chờ có sẵn trong dashboard.html (hiện vài giây đến lúc app nạp xong, lâu hơn trên điện thoại).
KHUNG_CHO = {
    "Dashboard shell loading": "Đang tải khung bảng tin", "Global": "Toàn cầu", "Live": "Trực tiếp", "Loading": "Đang tải",
    "Dashboard": "Bảng tin", "Preparing map and panels": "Đang chuẩn bị bản đồ và các ô", "Preparing dashboard": "Đang chuẩn bị bảng tin",
    "Dashboard is loading": "Bảng tin đang tải",
    "Map layers, panels, alerts, and analysis will appear here as soon as the app finishes loading.":
        "Lớp bản đồ, các ô, cảnh báo và phân tích sẽ hiện ra ở đây ngay khi tải xong.",
    "Panels": "Các ô", "Analysis": "Phân tích", "Primary View": "Màn hình chính", "Preparing workspace": "Đang chuẩn bị không gian làm việc",
    "The live workspace is reserving space for the map, panels, and current signals.": "Chỗ này dành cho bản đồ, các ô và tín hiệu hiện tại.",
    "Map Layers": "Lớp bản đồ", "Preparing overlays": "Đang chuẩn bị lớp phủ",
    "Geographic overlays and layer controls will hydrate into this reserved area.": "Lớp phủ địa lý và nút bật tắt lớp sẽ hiện ở đây.",
    "Signal Panels": "Các ô tín hiệu", "Preparing data": "Đang chuẩn bị dữ liệu",
    "Panel data and summaries will populate after the dashboard bundle starts.": "Dữ liệu và tóm tắt của các ô sẽ hiện ra sau khi tải xong.",
    "Context": "Bối cảnh", "Preparing context": "Đang chuẩn bị bối cảnh",
    "Supporting context cards keep their final dashboard slots stable.": "Các thẻ bối cảnh giữ nguyên chỗ để bố cục không nhảy.",
    "Preparing analysis": "Đang chuẩn bị phân tích", "Analysis modules will appear after data and settings are ready.":
        "Các mô-đun phân tích sẽ hiện ra khi dữ liệu và cài đặt sẵn sàng.",
    "Updates": "Cập nhật", "Preparing updates": "Đang chuẩn bị cập nhật",
    "Recent updates and refresh state will replace this placeholder.": "Cập nhật gần đây và trạng thái làm mới sẽ thay chỗ này.",
}
# Nhãn nhỏ viết thẳng trong mã của từng ô (tab, tiêu đề cột, mã hàng hoá, bảng quốc gia...), gặp khi rà trình duyệt 17/12/2026.
# Chữ dài (đoạn mô tả, tin) và tên riêng của nguồn không dịch.
NHAN_O = {
    "Performance": "Hiệu suất", "Valuations": "Định giá", "Financials": "Tài chính", "Health Care": "Y tế",
    "Consumer Disc.": "Tiêu dùng không thiết yếu", "Industrials": "Công nghiệp", "Con. Staples": "Tiêu dùng thiết yếu",
    "Utilities": "Tiện ích", "Materials": "Nguyên vật liệu", "Real Estate": "Bất động sản", "Comm. Svcs": "Truyền thông",
    "Semiconductors": "Bán dẫn", "Energy": "Năng lượng",
    "SILVER": "BẠC", "COPPER": "ĐỒNG", "PLATINUM": "BẠCH KIM", "PALLADIUM": "PALLADI", "ALUMINUM": "NHÔM", "GASOLINE": "XĂNG",
    "HEATING OIL": "DẦU SƯỞI", "URANIUM": "URANI", "LITHIUM": "LITHI", "WHEAT": "LÚA MÌ", "SOYBEANS": "ĐẬU TƯƠNG",
    "COFFEE": "CÀ PHÊ", "SUGAR": "ĐƯỜNG", "COCOA": "CA CAO", "CORN": "NGÔ", "COTTON": "BÔNG", "CRUDE OIL": "DẦU THÔ",
    "NATURAL GAS": "KHÍ TỰ NHIÊN", "NATGAS": "KHÍ TN", "Palladium": "Palladi", "Platinum": "Bạch kim", "WTI Crude": "Dầu thô WTI",
    "Silver": "Bạc", "Copper": "Đồng", "Brent Crude": "Dầu thô Brent", "Natural Gas": "Khí tự nhiên", "PAXG (gold)": "PAXG (vàng)",
    "Supply Chain Monitor": "Giám sát chuỗi cung ứng", "Chokepoints": "Điểm nghẽn", "Shipping": "Vận tải biển", "Minerals": "Khoáng sản",
    "Stress": "Căng thẳng", "Stress Index": "Chỉ số căng thẳng", "Financial Stress Indicator": "Chỉ báo căng thẳng tài chính",
    "Correlation series unavailable": "Chưa có chuỗi tương quan", "Bitcoin market conditions": "Điều kiện thị trường Bitcoin",
    "Liquidity": "Thanh khoản", "Regime": "Trạng thái", "BTC Trend": "Xu hướng BTC", "Hash Rate": "Tốc độ băm",
    "5d returns": "Lợi suất 5 ngày", "30d change": "Biến động 30 ngày", "Mayer Multiple": "Hệ số Mayer", "NORMAL": "BÌNH THƯỜNG",
    "ALIGNED": "ĐỒNG THUẬN", "RISK-ON": "ƯA RỦI RO", "RISK-OFF": "NÉ RỦI RO", "BEARISH": "GIẢM GIÁ", "BULLISH": "TĂNG GIÁ",
    "DECLINING": "ĐANG GIẢM", "RISING": "ĐANG TĂNG", "NEUTRAL": "TRUNG LẬP", "Bitcoin fund flows": "Dòng tiền quỹ Bitcoin",
    "EU Gas Storage (Fill %)": "Kho khí đốt EU (% đầy)", "withdrawing": "đang rút", "injecting": "đang bơm",
    "IEA Oil Stocks \u2014 Days of Cover": "Dự trữ dầu IEA, số ngày đáp ứng", "Below 90d": "Dưới 90 ngày",
    "Net Exporter": "Xuất khẩu ròng", "North America": "Bắc Mỹ", "Latin America & Caribbean": "Mỹ Latinh và Caribe",
    "Europe & Central Asia": "Châu Âu và Trung Á", "Sub-Saharan Africa": "Châu Phi cận Sahara",
    "East Asia & Pacific": "Đông Á và Thái Bình Dương", "South Asia": "Nam Á", "Middle East & N. Africa": "Trung Đông và Bắc Phi",
    "complete": "đầy đủ", "partial": "một phần", "Skip to main content": "Chuyển tới nội dung chính",
    "Market": "Thị trường", "Index": "Chỉ số", "Spread": "Chênh lệch", "Updated": "Cập nhật", "Pending data": "Chờ dữ liệu",
    "Tap a market row to drill in": "Chạm vào một dòng để xem chi tiết", "Ops": "Vận hành", "Flights": "Chuyến bay",
    "Airlines": "Hãng bay", "Track": "Theo dõi", "News": "Tin", "Prices": "Giá vé",
    "Asset": "Tài sản", "From \u2192 To": "Từ \u2192 Đến", "Capacity": "Công suất", "Status": "Trạng thái", "Facility": "Cơ sở",
    "Country \u00b7 Type": "Quốc gia \u00b7 Loại", "Evidence": "Bằng chứng", "Offline": "Ngừng hoạt động", "Disputed": "Có tranh chấp",
    "Operating": "Đang hoạt động", "operational": "đang hoạt động", "announced": "đã công bố", "Countries": "Quốc gia",
    "Conservation": "Tiết kiệm", "Consumer Support": "Hỗ trợ người tiêu dùng", "Transport": "Giao thông", "Taxation": "Thuế",
    "active": "đang áp dụng", "ended": "đã kết thúc", "Other": "Khác", "Active disruptions": "Gián đoạn đang diễn ra",
    "just now": "vừa xong", "Hormuz crisis": "Khủng hoảng Hormuz",
    # Bản tin quốc gia
    "Resilience": "Khả năng phục hồi", "Security": "An ninh", "Economy & trade": "Kinh tế và thương mại",
    "Resources & infrastructure": "Tài nguyên và hạ tầng", "Society": "Xã hội", "Sources": "Nguồn",
    "Explore this topic \u2197": "Xem chủ đề này \u2197", "Sign In": "Đăng nhập", "Sign in": "Đăng nhập",
    "Resilience Score": "Điểm khả năng phục hồi", "Sign in to unlock premium resilience scores.": "Đăng nhập để mở điểm khả năng phục hồi.",
    "Higher means more instability.": "Điểm càng cao càng bất ổn.",
    "Sources update independently. Observation dates stay with each measure.": "Mỗi nguồn cập nhật riêng. Ngày quan sát đi kèm từng chỉ số.",
    "Signal coverage is partial. Unavailable inputs are not evidence of zero activity.":
        "Dữ liệu tín hiệu chưa đủ. Mục chưa có dữ liệu không có nghĩa là không có hoạt động.",
    "Unavailable": "Chưa có", "unavailable": "chưa có", "Unknown": "Chưa rõ", "Industrial Activity": "Hoạt động công nghiệp",
    "Housing Cycle": "Chu kỳ nhà ở", "National Debt": "Nợ quốc gia", "Trade Flows": "Dòng thương mại",
    "Tariff Trends": "Xu hướng thuế quan", "Trade Exposure": "Mức phơi nhiễm thương mại", "Cost Shock Calculator": "Tính cú sốc chi phí",
    "Product Imports": "Nhập khẩu theo sản phẩm", "Energy Profile": "Hồ sơ năng lượng", "Maritime Activity": "Hoạt động hàng hải",
    "Instability Regime": "Trạng thái bất ổn", "Country Instability Index": "Chỉ số bất ổn quốc gia", "Electricity Mix": "Cơ cấu điện",
}
# Dòng trạng thái đầu bản tin quốc gia: "8 sections ready \u00b7 5 unavailable \u00b7 13 Pro" (từng đoạn cách nhau bằng dấu chấm giữa).
# Cửa sổ "Mission" (chọn góc nhìn: mission-picker-popover.ts, mission-presets.ts, event-handlers.ts): toàn chữ viết thẳng trong mã,
# gồm cả thuộc tính title, aria-label, placeholder. Mission dịch là "Góc nhìn".
MISSION = {
    "Mission": "Góc nhìn", "Mission presets": "Các góc nhìn có sẵn", "Close mission presets": "Đóng",
    "What do you want to watch?": "Bạn muốn theo dõi gì?", "Start with a view": "Chọn một góc nhìn để bắt đầu",
    "Active view": "Góc nhìn đang dùng", "Keep default view": "Giữ giao diện mặc định", "Reset": "Đặt lại", "Choose": "Chọn",
    "Quick Country Brief": "Tra nhanh quốc gia", "Jump to any country brief": "Mở bản tin của một quốc gia",
    "More countries…": "Thêm quốc gia…",
    "Crisis & Security": "Khủng hoảng và an ninh", "Supply-Chain Risk": "Rủi ro chuỗi cung ứng", "Energy Security": "An ninh năng lượng",
    "Breaking World News": "Tin nóng thế giới", "Markets & Macro": "Thị trường và vĩ mô", "Tech / AI Watcher": "Theo dõi công nghệ và AI",
    "Good News Explorer": "Khám phá tin vui", "NQ Day Trader": "Giao dịch trong ngày NQ", "Track a Country": "Theo dõi một quốc gia",
    "Protective Travel": "Du lịch an toàn", "Supply": "Chuỗi cung ứng", "Energy": "Năng lượng", "Tech": "Công nghệ", "Good": "Tin vui",
    "Travel": "Du lịch",
    "Conflict, posture, instability, and live intelligence.": "Xung đột, thế trận, bất ổn và tình báo trực tiếp.",
    "Routes, chokepoints, country risk, and commodities.": "Tuyến đường, điểm nghẽn, rủi ro quốc gia và hàng hoá.",
    "Pipelines, storage, tankers, outages, and disruption logs.": "Đường ống, kho chứa, tàu chở dầu, mất điện và nhật ký gián đoạn.",
    "Breaking news, source context, webcams, advisories, and social signal.": "Tin nóng, bối cảnh nguồn tin, webcam, cảnh báo và tín hiệu mạng xã hội.",
    "Stocks, market breadth, earnings, macro signals, and event context.": "Cổ phiếu, độ rộng thị trường, lợi nhuận, tín hiệu vĩ mô và bối cảnh sự kiện.",
    "AI labs, startups, chips, cloud, cyber, and regulation signals.": "Phòng thí nghiệm AI, khởi nghiệp, chip, đám mây, an ninh mạng và quy định.",
    "Progress, breakthroughs, conservation wins, and clean-energy momentum.": "Tiến bộ, đột phá, thành quả bảo tồn và đà năng lượng sạch.",
    "E-mini Nasdaq-100 context, catalysts, and curated NQ news.": "Bối cảnh E-mini Nasdaq-100, chất xúc tác và tin NQ chọn lọc.",
    "Track the countries you care about \u2014 instability, sanctions, displacement, and risk in one view.":
        "Theo dõi các quốc gia bạn quan tâm: bất ổn, trừng phạt, di dời dân và rủi ro trong một màn hình.",
    "Security, health, aviation and connectivity signals for a trip. Choose the countries and dates.":
        "Tín hiệu an ninh, y tế, hàng không và kết nối cho chuyến đi. Chọn quốc gia và ngày đi.",
    "Live headlines, regional feeds, webcams, and world events.": "Tin nóng, nguồn tin khu vực, webcam và sự kiện thế giới.",
    "Equities, commodities, macro signals, and market breadth.": "Cổ phiếu, hàng hoá, tín hiệu vĩ mô và độ rộng thị trường.",
    "Active conflicts, military posture, instability, and alerts.": "Xung đột đang diễn ra, thế trận quân sự, bất ổn và cảnh báo.",
    "Instability, sanctions, advisories, and risk in one view.": "Bất ổn, trừng phạt, cảnh báo và rủi ro trong một màn hình.",
}
# Chú thích ô Theo dõi ngân hàng trung ương: mã gốc gọi t() ngay khi nạp module, lúc gói ngôn ngữ chưa sẵn, nên hiện nguyên khoá.
KHOA_THO = {
    "components.centralBankWatch.infoTooltip": "Theo dõi ngân hàng trung ương: tuyên bố, quyết định lãi suất và thông cáo mới nhất "
    "của Cục Dự trữ Liên bang, Ngân hàng Trung ương Châu Âu, Ngân hàng Anh và các ngân hàng trung ương lớn khác.",
}
# Nhãn nhỏ và chẩn đoán nguồn ở bảng quốc gia, bảng của biến thể Năng lượng, khung phân tích AI. Tên riêng và nội dung tin giữ nguyên.
NHAN_NHO = {
    "Export report ↗": "Xuất báo cáo ↗",
    "low · → stable": "thấp · → ổn định",
    "↑ rising": "↑ đang tăng",
    "↓ falling": "↓ đang giảm",
    "→ stable": "→ ổn định",
    "Visual band: HIGH": "Mức: CAO",
    "Visual band: MEDIUM": "Mức: TRUNG BÌNH",
    "Visual band: LOW": "Mức: THẤP",
    "Economic": "Kinh tế",
    "Infra & Supply": "Hạ tầng và nguồn cung",
    "Social & Gov": "Xã hội và quản trị",
    "Health & Food": "Y tế và lương thực",
    "Recovery": "Phục hồi",
    "Macro": "Vĩ mô",
    "Currency": "Tiền tệ",
    "Trade": "Thương mại",
    "Fin. Exposure": "Rủi ro tài chính",
    "Cyber": "An ninh mạng",
    "Logistics": "Hậu cần",
    "Infra": "Hạ tầng",
    "Gov": "Quản trị",
    "Social": "Xã hội",
    "Conflict": "Xung đột",
    "Info": "Thông tin",
    "Edu": "Giáo dục",
    "Health": "Y tế",
    "Food": "Lương thực",
    "Fiscal": "Tài khoá",
    "Reserves": "Dự trữ",
    "Ext Debt": "Nợ nước ngoài",
    "Imports": "Nhập khẩu",
    "Continuity": "Tính liên tục",
    "Fuel": "Nhiên liệu",
    "Liquid Reserves": "Dự trữ thanh khoản",
    "Sovereign Wealth": "Quỹ đầu tư quốc gia",
    "Configured structured facts source: Wikidata.": "Nguồn số liệu có cấu trúc: Wikidata.",
    "Description: Wikipedia.": "Mô tả: Wikipedia.",
    "Reference years are not supplied.": "Nguồn không ghi năm tham chiếu.",
    "president": "Tổng thống",
    "MILITARY": "QUÂN SỰ",
    "PROTEST": "BIỂU TÌNH",
    "HIGH": "CAO",
    "Source time unknown": "Không rõ giờ của nguồn",
    "Flight counts include observations licensed for redistribution through this connection.": "Số chuyến bay gồm các quan sát được phép phân phối lại qua kết nối này.",
    "outages": "mất kết nối",
    "unrest": "bất ổn",
    "fires": "cháy",
    "radiation": "phóng xạ",
    "sanctions": "trừng phạt",
    "conflict": "xung đột",
    "posture": "thế trận",
    "imagery": "ảnh vệ tinh",
    "water": "nguồn nước",
    "military": "quân sự",
    "observed": "có quan sát",
    "observed · partial": "có quan sát · một phần",
    "unavailable · partial": "chưa có · một phần",
    "Fetched: unknown": "Lấy lúc: không rõ",
    "Computed: unknown": "Tính lúc: không rõ",
    "GDELT; media-location signals are unverified": "GDELT; vị trí suy từ báo chí chưa được kiểm chứng",
    "Redistributable flight providers; AIS / USNI": "Nhà cung cấp chuyến bay được phép phân phối lại; AIS / USNI",
    "Fixed country activity viewport and existing geographic projection": "Khung địa lý cố định của quốc gia",
    "Conflict source is disabled or its snapshot is unavailable.": "Nguồn xung đột đang tắt hoặc chưa có bản chụp.",
    "Source coverage unavailable. Conflict source is disabled or its snapshot is unavailable.": "Nguồn chưa phủ. Nguồn xung đột đang tắt hoặc chưa có bản chụp.",
    "Source coverage unavailable. No existing posture target applies to this country.": "Nguồn chưa phủ. Chưa có mục tiêu thế trận nào cho quốc gia này.",
    "Source coverage unavailable. Change scoring is not yet published for this country's watched sites.": "Nguồn chưa phủ. Chưa công bố điểm thay đổi cho các địa điểm theo dõi của quốc gia này.",
    "Source coverage unavailable. Source fallback cannot confirm empty country observations.": "Nguồn chưa phủ. Nguồn dự phòng không xác nhận được là không có quan sát.",
    "? Unreviewed": "? Chưa duyệt",
    "! Caution": "! Thận trọng",
    "Sanctioned entities, vessels, and aircraft linked to this country.": "Tổ chức, tàu và máy bay bị trừng phạt có liên quan tới quốc gia này.",
    "Real GDP Growth": "Tăng trưởng GDP thực",
    "CPI Inflation": "Lạm phát CPI",
    "Primary Balance": "Cán cân cơ bản",
    "GDP / Capita": "GDP bình quân đầu người",
    "Direction of Sentinel-5P tropospheric NO2 over the latest 56-day window against the same dates in prior years, after a 10% dead band. Contains modified Copernicus Sentinel data.": "Hướng thay đổi NO2 tầng đối lưu (vệ tinh Sentinel-5P) trong 56 ngày gần nhất so cùng kỳ các năm trước, bỏ qua dao động dưới 10%. Có dùng dữ liệu Copernicus Sentinel đã xử lý.",
    "This section could not be loaded. Retry to refresh it.": "Không tải được mục này. Thử lại để làm mới.",
    "BIS quarterly real residential and commercial property price indices plus household debt service ratio \u2014 early-warning signals for credit / property cycle turns.": "Chỉ số giá nhà ở và thương mại thực theo quý của BIS cùng tỷ lệ trả nợ của hộ gia đình: tín hiệu sớm về khúc ngoặt chu kỳ tín dụng, bất động sản.",
    "Residential property": "Nhà ở",
    "Real price index": "Chỉ số giá thực",
    "year over year": "so cùng kỳ năm trước",
    "quarter over quarter": "so quý trước",
    "Commercial property": "Bất động sản thương mại",
    "Household debt service": "Trả nợ của hộ gia đình",
    "% of income": "% thu nhập",
    "Real prices are adjusted for inflation. Debt service measures household payments relative to income.": "Giá thực đã trừ lạm phát. Tỷ lệ trả nợ là tiền hộ gia đình trả so với thu nhập.",
    "Government debt-to-GDP ratio, total debt, and year-over-year change in the ratio.": "Nợ chính phủ trên GDP, tổng nợ và thay đổi của tỷ lệ so năm trước.",
    "Top Comtrade trade flows sorted by value, with partner and commodity.": "Các dòng thương mại lớn nhất theo Comtrade, kèm đối tác và mặt hàng.",
    "Effective tariff rate and historical trend direction.": "Thuế quan thực tế và xu hướng theo thời gian.",
    "Chokepoints most critical to this country's imports by sector": "Điểm nghẽn quan trọng nhất với hàng nhập khẩu của quốc gia theo ngành",
    "Top imported products by HS4 code with supplier breakdown and concentration risk.": "Sản phẩm nhập khẩu lớn nhất theo mã HS4, kèm nhà cung cấp và rủi ro tập trung.",
    "Oil import dependency, chokepoint exposure, and energy shock data from JODI, IEA, and PortWatch.": "Phụ thuộc nhập khẩu dầu, phơi nhiễm điểm nghẽn và cú sốc năng lượng từ JODI, IEA, PortWatch.",
    "Upgrade to PRO for sanctions data": "Cần hạng Thân thiết để xem dữ liệu trừng phạt",
    "Upgrade to PRO for national debt data": "Cần hạng Thân thiết để xem nợ quốc gia",
    "Upgrade to PRO for trade flow data": "Cần hạng Thân thiết để xem dòng thương mại",
    "Upgrade to PRO for tariff trend data": "Cần hạng Thân thiết để xem xu hướng thuế quan",
    "Upgrade to PRO for trade exposure": "Cần hạng Thân thiết để xem phơi nhiễm thương mại",
    "Upgrade to PRO for multi-sector cost shock modelling": "Cần hạng Thân thiết để xem mô phỏng cú sốc chi phí",
    "Upgrade to PRO for product import data": "Cần hạng Thân thiết để xem dữ liệu nhập khẩu",
    "Upgrade to PRO for energy shock scenarios": "Cần hạng Thân thiết để xem kịch bản cú sốc năng lượng",
    "Open": "Mở", "Open →": "Mở →", "Synthesize today’s situation & risks…": "Tổng hợp tình hình và rủi ro hôm nay…",
    "Minimize WM Analyst dock": "Thu nhỏ WM Analyst",
    "Shock Scenario": "Kịch bản cú sốc",
    "Import dependency:": "Phụ thuộc nhập khẩu:",
    "Net exporter": "Xuất khẩu ròng",
    "Product": "Sản phẩm",
    "Demand": "Nhu cầu",
    "Gasoline": "Xăng",
    "Diesel": "Dầu diesel",
    "Jet fuel": "Nhiên liệu bay",
    "Liquefied petroleum gas": "Khí dầu mỏ hoá lỏng (LPG)",
    "Crude": "Dầu thô",
    "Source: JODI": "Nguồn: JODI",
    "IEA oil stocks: Net Exporter": "Dự trữ dầu IEA: xuất khẩu ròng",
    "Electricity\nMix": "Cơ cấu\nđiện",
    "Monthly\nMix": "Cơ cấu\ntháng",
    "Monthly Generation Mix (observation month not supplied)": "Cơ cấu phát điện theo tháng (nguồn không ghi tháng)",
    "Source: Ember Climate (monthly)": "Nguồn: Ember Climate (theo tháng)",
    "Port-level tanker call volume and estimated import/export cargo weight over 30 days. Source: IMF PortWatch.": "Lượt tàu chở dầu cập từng cảng và khối lượng hàng nhập, xuất ước tính trong 30 ngày. Nguồn: IMF PortWatch.",
    "Port": "Cảng",
    "Tanker Calls (30d)": "Lượt tàu dầu (30 ngày)",
    "Trend": "Xu hướng",
    "Import cargo (tonnes)": "Hàng nhập (tấn)",
    "Export cargo (tonnes)": "Hàng xuất (tấn)",
    "Export evidence bundle as Markdown (PRO)": "Xuất bộ bằng chứng dạng Markdown (cần hạng Thân thiết)",
    "Preview only": "Chỉ xem trước",
    "Asset": "Công trình",
    "From → To": "Từ → Đến",
    "Capacity": "Công suất",
    "Status": "Trạng thái",
    "Disputed": "Tranh chấp",
    "Facility": "Cơ sở",
    "Country · Type": "Quốc gia · Loại",
    "Evidence": "Bằng chứng",
    "· stale": "· cũ",
    "Crude hub": "Trung tâm dầu thô",
    "LNG export": "Xuất LNG",
    "LNG import": "Nhập LNG",
    "Sabotage": "Phá hoại",
    "Sanction": "Trừng phạt",
    "Mechanical": "Hỏng hóc",
    "Maintenance": "Bảo trì",
    "Weather": "Thời tiết",
    "Commercial": "Thương mại",
    "Other": "Khác",
    "War": "Chiến sự",
    "Event": "Sự kiện",
    "Window": "Thời gian",
    "Offline": "Ngừng",
    "Resolved": "Đã khắc phục",
    "Ongoing": "Đang diễn ra",
    "ongoing": "đang diễn ra",
    "pipeline": "đường ống",
    "Disrupted": "Gián đoạn",
    "EU Gas": "Khí EU",
    "Active disruptions": "Gián đoạn đang diễn ra",
    "Updated": "Cập nhật",
    "just now": "vừa xong",
    "Hormuz crisis": "Khủng hoảng Hormuz",
    "Pipelines & Chokepoints": "Đường ống và điểm nghẽn",
    "Strategic Chokepoints": "Điểm nghẽn chiến lược",
    "Natural Gas & LNG": "Khí đốt và LNG",
    "Country Brief": "Bản tin quốc gia",
    "Market Brief": "Bản tin thị trường",
    "Deduction": "Suy luận",
    "Insights": "Phân tích",
    "built-in": "có sẵn",
    "Ray Dalio Macroeconomic Cycles": "Chu kỳ kinh tế vĩ mô của Ray Dalio",
    "Debt cycles, wealth gaps, reserve currency dynamics": "Chu kỳ nợ, chênh lệch giàu nghèo, đồng tiền dự trữ",
    "Warren Buffett Value & Risk": "Giá trị và rủi ro theo Warren Buffett",
    "Durable moat, management quality, margin of safety": "Lợi thế bền vững, chất lượng quản trị, biên an toàn",
    "Adversarial Geopolitical Equilibrium": "Cân bằng địa chính trị đối đầu",
    "Game theory, actor payoffs, power balance, credible commitments": "Lý thuyết trò chơi, lợi ích các bên, cân bằng quyền lực, cam kết đáng tin",
    "PMESII-PT Analysis": "Phân tích PMESII-PT",
    "Political, Military, Economic, Social, Infrastructure, Information, Physical, Time": "Chính trị, quân sự, kinh tế, xã hội, hạ tầng, thông tin, địa lý, thời gian",
    "Red Team Devil's Advocate": "Phản biện kiểu đội đỏ",
    "Challenge consensus, steelman contrarian, surface hidden assumptions": "Thách thức ý kiến số đông, dựng phản biện mạnh nhất, lộ giả định ẩn",
}
# Mẫu có số hay tên đi kèm (chuỗi ngắn trong cửa sổ Mission, thông báo).
MAU_DICH = [
    [r"^More views \((\d+)\)$", "Thêm góc nhìn ($1)"],
    [r"^Open (.+) Country Brief$", "Mở bản tin quốc gia $1"],
    [r"^Move (.+) panel; arrow keys reorder, Page Up moves to sidebar, Page Down moves below map$",
     "Di chuyển ô $1; phím mũi tên để sắp xếp, Page Up đưa sang cột bên, Page Down đưa xuống dưới bản đồ"],
    [r"^News coverage: (\w+) [\u2014-] ([\d,]+) publishers, ([\d,]+) stories reviewed, top ([\d,]+) shown, feeds (\S+), categories (\S+)$",
     "Độ phủ tin: $1, $2 nhà xuất bản, $3 bài đã xét, hiện $4 bài đầu, nguồn cấp $5, nhóm $6"],
    [r"^News coverage: (\w+) [\u2014-] ([\d,]+) publishers, ([\d,]+) stories reviewed, top ([\d,]+) shown$",
     "Độ phủ tin: $1, $2 nhà xuất bản, $3 bài đã xét, hiện $4 bài đầu"],
    [r"^\. Every configured category was covered; ([\d,]+) feeds did not complete\.$",
     ". Mọi nhóm đã cấu hình đều được phủ; $1 nguồn cấp chưa hoàn tất."],
    [r"^Updated (.+)$", "Cập nhật $1"],
    [r"^Read all (\d+) headlines \u2197$", "Đọc cả $1 tin \u2197"],
    [r"^(\W*)Critical headlines in scope: (\d+)$", "$1Tin nghiêm trọng liên quan: $2"],
    [r"^(\d+) events \u00b7 (\d+) ongoing$", "$1 sự kiện \u00b7 $2 đang diễn ra"],
    [r"^No confirmed shortages as of (\S+)$", "Tính đến $1 chưa có vụ thiếu nhiên liệu nào được xác nhận"],
    [r"^Baseline: (\d+) \| Stress: (\d+)$", "Nền: $1 | Căng thẳng: $2"],
    [r"^Coverage (\d+%.*)$", "Độ phủ $1"],
    [r"^(\d+) eligible military flight observations$", "$1 quan sát chuyến bay quân sự hợp lệ"],
    [r"^(\d+) unrest observations in the returned source profile$", "$1 quan sát bất ổn từ nguồn"],
    [r"^Fetched (\d{4}-\d\d-\d\d \d\d:\d\d UTC)$", "Lấy lúc $1"],
    [r"^Country-coded observations in the existing source profile\. Included source rows: (\d+); omitted by local bounds: (\d+)$", "Quan sát gắn mã quốc gia từ nguồn. Số dòng tính: $1; bỏ do ngoài khung: $2"],
    [r"^Country-coded observations in the existing source profile\. Included source rows: (\d+); omitted by local bounds: (\d+)\. The upstream sample was selected before country filtering$", "Quan sát gắn mã quốc gia từ nguồn. Số dòng tính: $1; bỏ do ngoài khung: $2. Mẫu của nguồn được chọn trước khi lọc theo quốc gia"],
    [r"^Coordinate-only records within the fixed country activity viewport; not national territory\. Included source rows: (\d+); omitted by local bounds: (\d+)\. The upstream sample was selected before country filtering$", "Bản ghi chỉ có toạ độ nằm trong khung địa lý của quốc gia, không phải lãnh thổ. Số dòng tính: $1; bỏ do ngoài khung: $2. Mẫu của nguồn được chọn trước khi lọc"],
    [r"^\u2693 T\u00e0u chi\u1ebfn unavailable$", "⚓ Tàu chiến: chưa có"],
    [r"^Probability: (\d+%)$", "Xác suất: $1"],
    [r"^Volume: (.+)$", "Khối lượng: $1"],
    [r"^Contract: (\S+)$", "Hợp đồng: $1"],
    [r"^Ends (.+)$", "Kết thúc $1"],
    [r"^Data: (\d{4}) \(OWID\)$", "Số liệu: $1 (OWID)"],
    [r"^Oil Product Supply \((\S+)\)$", "Cung sản phẩm dầu ($1)"],
    [r"^Gas demand \((\S+)\): (.+)$", "Nhu cầu khí ($1): $2"],
    [r"^Fossil  (\d+%)$", "Hoá thạch $1"],
    [r"^Renewable  (\d+%)$", "Tái tạo $1"],
    [r"^Nuclear  (\d+%)$", "Hạt nhân $1"],
    [r"^Coal  (\d+%)$", "Than $1"],
    [r"^Oil  (\d+%)$", "Dầu $1"],
    [r"^Gas  (\d+%)$", "Khí $1"],
    [r"^Hydro  (\d+%)$", "Thuỷ điện $1"],
    [r"^Wind  (\d+%)$", "Gió $1"],
    [r"^Solar  (\d+%)$", "Mặt trời $1"],
    [r"^Other renew  (\d+%)$", "Tái tạo khác $1"],
    [r"^Fossil breakdown: Coal (\d+%), Gas (\d+%)$", "Trong hoá thạch: than $1, khí $2"],
    [r"^Liquefied natural gas (\d+%)$", "Khí hoá lỏng (LNG) $1"],
    [r"^Pipeline (\d+%)$", "Đường ống $1"],
    [r"^Total demand: (.+)$", "Tổng nhu cầu: $1"],
    [r"^Energy disruptions in (\w+)$", "Gián đoạn năng lượng tại $1"],
    [r"^(\d+) resolved$", "$1 đã khắc phục"],
    [r"^Pipelines touching (\w+)$", "Đường ống đi qua $1"],
    [r"^(\d+) pipelines$", "$1 đường ống"],
    [r"^Storage in (\w+)$", "Kho chứa tại $1"],
    [r"^(\d+) facilities$", "$1 cơ sở"],
    [r"^\+(\d+) more$", "+$1 nữa"],
    [r"^Market data snapshot: (\S+)\. This time applies to the list\. Quote times are not supplied\.$", "Dữ liệu thị trường chụp lúc $1, áp dụng cho cả danh sách. Nguồn không ghi giờ từng giá."],
    [r"^Day (\d+)$", "Ngày $1"],
    [r"^(.+ \u00b7 \u2191) Rising$", "$1 Đang tăng"], [r"^(.+ \u00b7 \u2193) Falling$", "$1 Đang giảm"],
    [r"^(\d+/100) \(low\)$", "$1 (thấp)"], [r"^(\d+/100) \(high\)$", "$1 (cao)"], [r"^(\d+/100) \(elevated\)$", "$1 (tăng cao)"],
    [r"^IMF WEO \u00b7 Year (\d+) \u00b7 IMF published (\S+)$", "IMF WEO \u00b7 Năm $1 \u00b7 IMF công bố $2"],
    [r"^Source: (IEA \u00b7 \S+)$", "Nguồn: $1"],
    [r"^Reported level: high$", "Mức được báo: cao"], [r"^Reported level: medium$", "Mức được báo: trung bình"],
    [r"^Reported level: low$", "Mức được báo: thấp"], [r"^Reported level: critical$", "Mức được báo: nghiêm trọng"],
    [r"^(\d+) near \u00b7 (\d+) inside borders$", "$1 ở gần \u00b7 $2 trong biên giới"],
    [r"^Source type not yet reviewed\. Source tier (\d); independent of article severity\.$", "Chưa duyệt loại nguồn. Nguồn hạng $1, không phụ thuộc mức nghiêm trọng của bài."],
    [r"^Major news outlet\. Source tier (\d); independent of article severity\.$", "Báo lớn. Nguồn hạng $1, không phụ thuộc mức nghiêm trọng của bài."],
    [r"^Market / financial outlet\. Source tier (\d); independent of article severity\.$", "Báo tài chính, thị trường. Nguồn hạng $1, không phụ thuộc mức nghiêm trọng của bài."],
    [r"^Specialist / intel outlet\. Source tier (\d); independent of article severity\.$", "Trang chuyên ngành, tình báo. Nguồn hạng $1, không phụ thuộc mức nghiêm trọng của bài."],
    [r"^(.+): no data$", "$1: không có dữ liệu"],
    [r"^Mission: (.+)$", "Góc nhìn: $1"],
    [r"^Mission preset applied: (.+)$", "Đã áp dụng góc nhìn: $1"],
]
TU_DIEN = {**DICH_THEM, **TEN_O, **KHUNG_CHO, **NHAN_O, **MISSION, **KHOA_THO, **NHAN_NHO}
DICH_THEM_SCRIPT = r"""(function(){try{
var vi=(new URLSearchParams(location.search).get('lang')||localStorage.getItem('wm-locale-explicit')||'vi').indexOf('vi')===0;
if(!vi||!window.MutationObserver)return;var D=__D__,M=__M__,cho=[],hen=0,AT=['title','aria-label','placeholder'];
M=M.map(function(x){return[new RegExp(x[0]),x[1]]});
var TT=[[/^(\d+) sections ready$/,'$1 mục sẵn sàng'],[/^(\d+) loading$/,'$1 đang tải'],[/^(\d+) unavailable$/,'$1 chưa có dữ liệu'],[/^(\d+) Pro$/,'$1 cần Pro']];
function dich(k){var v=Object.prototype.hasOwnProperty.call(D,k)?D[k]:'';if(v)return v;
 var c=/^(.+?): (\d+)% coverage, (.+)$/.exec(k);
 if(c)return (D[c[1]]||c[1])+': phủ '+c[2]+'%, '+c[3].split(' | ').map(function(p){return D[p]||p}).join(' | ');
 if(/^\d+ sections ready/.test(k)){return k.split(' \u00b7 ').map(function(p){for(var i=0;i<TT.length;i++)if(TT[i][0].test(p))return p.replace(TT[i][0],TT[i][1]);return p}).join(' \u00b7 ')}var m=/^Data from (\d{4})$/.exec(k);if(m)return 'Số liệu năm '+m[1];
 for(var i=0;i<M.length;i++){m=M[i][0].exec(k);if(m){v=M[i][1].replace(/\$(\d)/g,function(a,j){return D[m[j]]||m[j]});return v}}}
function at(e){if(!e.getAttribute)return;AT.forEach(function(a){var k=e.getAttribute(a);if(k){var v=dich(k.trim());if(v&&v!==k)e.setAttribute(a,v)}})}
function sua(n){if(n.nodeType===3){var t=n.nodeValue,k=t.trim(),v=dich(k);
 if(v&&k!==v)n.nodeValue=t.replace(k,v);return}
 if(n.nodeType!==1||n.tagName==='SCRIPT'||n.tagName==='STYLE')return;
 at(n);var w=document.createTreeWalker(n,5),x;
 while((x=w.nextNode())){if(x.nodeType===3)sua(x);else if(x.tagName!=='SCRIPT'&&x.tagName!=='STYLE')at(x)}}
function chay(){hen=0;var a=cho;cho=[];a.forEach(sua)}
function bat(){sua(document.body);new MutationObserver(function(ds){ds.forEach(function(d){d.addedNodes.forEach(function(n){cho.push(n)})});
 if(!hen)hen=setTimeout(chay,30)}).observe(document.body,{childList:true,subtree:true})}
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
    mac_dinh += f'<script nonce="{NONCE}">{chan_ngoai()}</script>\n<script nonce="{NONCE}">{DANG_NHAP}</script>\n'
    out = thay_mot(r"(<head[^>]*>)", lambda m: m.group(1) + "\n" + ghi_chu + mac_dinh + AN_PRO + "\n", out)
    dai = DAI.format(trang_chu=TRANG_CHU, goc=GOC, ma_nguon=MA_NGUON)
    dai_script = DAI_SCRIPT.replace("GOC", GOC).replace("NGUON", MA_NGUON)
    dich_them = (DICH_THEM_SCRIPT.replace("__D__", json.dumps(TU_DIEN, ensure_ascii=False))
                 .replace("__M__", json.dumps(MAU_DICH, ensure_ascii=False)))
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
