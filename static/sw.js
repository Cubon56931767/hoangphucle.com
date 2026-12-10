/* Service worker của hoangphucle.com: cài trang như một ứng dụng, và vẫn đọc được khi mất mạng.
   Trang (HTML): lấy bản mới từ mạng trước; mất mạng thì dùng bản đã xem gần nhất, không có thì trang "Mất kết nối".
   File tĩnh (CSS, JS, ảnh): dùng bản đã lưu cho nhanh, đồng thời tải bản mới ở nền. File có ?v= thì không cần
   tải lại, vì sửa file là v đổi, thành địa chỉ mới.
   Không bao giờ lưu: trang quản trị, dữ liệu JSON (giá, bảng tin), form gửi đi, file tải về, ảnh xem trước. */
"use strict";

// Đổi số này thì bản cũ (có thể đã lưu trang lúc chủ trang đăng nhập) bị xoá khi service worker mới chạy.
var VERSION = "hp-v7";
var PAGES = VERSION + "-trang";
var STATIC = VERSION + "-tinh";
var OFFLINE = "/offline";
var PAGES_MAX = 40;

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(PAGES).then(function (cache) {
      return cache.add(new Request(OFFLINE, { cache: "reload" }));
    }).then(function () {
      return self.skipWaiting();
    })
  );
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys().then(function (names) {
      return Promise.all(names.filter(function (name) {
        return name.indexOf(VERSION) !== 0;
      }).map(function (name) {
        return caches.delete(name);
      }));
    }).then(function () {
      return self.clients.claim();
    })
  );
});

function skip(url, request) {
  return request.method !== "GET" || url.origin !== self.location.origin ||
    /^\/(admin|og\/|hen\/|ngau-nhien|thu-vien\/[^/]+\/tai)/.test(url.pathname) || /\.json$/.test(url.pathname) ||
    url.pathname === "/webmention" || url.pathname === "/sw.js";
}

function trim(cache) {
  return cache.keys().then(function (keys) {
    if (keys.length <= PAGES_MAX) return null;
    return Promise.all(keys.slice(0, keys.length - PAGES_MAX).filter(function (key) {
      return new URL(key.url).pathname !== OFFLINE;
    }).map(function (key) {
      return cache.delete(key);
    }));
  });
}

// Có bản mới của một file tĩnh thì bỏ các bản cũ của chính file đó, để bộ nhớ của khách không phình theo mỗi lần sửa trang.
function dropOlder(cache, url) {
  return cache.keys().then(function (keys) {
    return Promise.all(keys.filter(function (key) {
      var old = new URL(key.url);
      return old.pathname === url.pathname && old.search !== url.search;
    }).map(function (key) {
      return cache.delete(key);
    }));
  });
}

self.addEventListener("fetch", function (event) {
  var request = event.request;
  var url = new URL(request.url);
  if (skip(url, request)) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).then(function (response) {
        // Trang có noindex (bài nháp, tài liệu chỉ chia sẻ bằng link, trang chủ trang đang đăng nhập xem) không lưu lại.
        var robots = response.headers.get("X-Robots-Tag") || "";
        if (response.ok && response.type === "basic" && robots.indexOf("noindex") === -1) {
          var copy = response.clone();
          caches.open(PAGES).then(function (cache) {
            return cache.put(request, copy).then(function () { return trim(cache); });
          });
        }
        return response;
      }).catch(function () {
        return caches.match(request).then(function (cached) {
          return cached || caches.match(OFFLINE);
        });
      })
    );
    return;
  }

  if (url.pathname.indexOf("/static/") === 0 || url.pathname === "/favicon.ico") {
    // File có ?v= (giờ sửa file) không bao giờ đổi dưới cùng địa chỉ: đã lưu thì dùng luôn, không tải lại.
    var versioned = url.searchParams.has("v");
    event.respondWith(
      caches.open(STATIC).then(function (cache) {
        return cache.match(request).then(function (cached) {
          if (cached && versioned) return cached;
          var fresh = fetch(request).then(function (response) {
            if (response.ok) {
              cache.put(request, response.clone()).then(function () {
                return versioned ? dropOlder(cache, url) : null;
              });
            }
            return response;
          }).catch(function () {
            // Mất mạng mà trang đã lưu cần bản cũ (đã bỏ): dùng bản đang có của cùng file đó.
            return cached || cache.match(request, { ignoreSearch: true });
          });
          return cached || fresh;
        });
      })
    );
  }
});
