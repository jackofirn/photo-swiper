// ==UserScript==
// @name         Photo Swiper bridge (experimental)
// @namespace    photo-swiper
// @version      __VERSION__
// @description  Lets the Photo Swiper app on this computer list photos and move the ones you confirm to Google Photos' trash.
// @match        https://photos.google.com/*
// @noframes
// @run-at       document-idle
// @grant        GM_xmlhttpRequest
// @grant        unsafeWindow
// @connect      127.0.0.1
// @connect      googleusercontent.com
// ==/UserScript==
// Unofficial, and not made or endorsed by Google. It makes undocumented requests that can stop working at any time.
// Private: the pairing key below is yours. Don't share this file.
//
// It can do four things: list photos, fetch a preview, move photos to the trash, move them back. The request for each
// is built here, so the app can't ask for anything else. There is no way to delete or to empty the trash.
(function () {
  "use strict";
  var APP = __APP__, TOKEN = __TOKEN__, PAGE = 500;
  if (document.getElementById("photo-swiper-bridge")) return;
  var badge = document.createElement("div");
  badge.id = "photo-swiper-bridge";
  badge.setAttribute("role", "status");
  badge.style.cssText = "position:fixed;right:12px;bottom:12px;z-index:2147483647;max-width:280px;padding:10px 14px;" +
    "font:14px/1.4 system-ui,sans-serif;background:#202124;color:#fff;border:1px solid #888;border-radius:10px";
  document.documentElement.appendChild(badge);
  function show(text) { badge.textContent = "Photo Swiper bridge: " + text; }
  show("connecting…");

  function page(name) {                    // a value the Google Photos page keeps for its own requests
    var w = unsafeWindow.WIZ_global_data;
    return w && typeof w[name] === "string" ? w[name] : "";
  }
  var FORM_TOKEN = "SNlM0e", ACCOUNT = "oPEP7c", BUILD = "cfb2h", SESSION = "FdrFJe", BASE = "eptZe";

  function app(path, body, type) {
    return new Promise(function (ok, fail) {
      GM_xmlhttpRequest({method: "POST", url: APP + path, data: body, timeout: 40000, anonymous: true,
        headers: {"Authorization": "Bearer " + TOKEN, "Content-Type": type || "application/json"},
        onload: ok, onerror: fail, ontimeout: fail, onabort: fail});
    });
  }

  function google(rpc, payload) {
    var query = new URLSearchParams({"rpcids": rpc, "source-path": location.pathname, "bl": page(BUILD), "rt": "c"});
    if (page(SESSION)) query.set("f.sid", page(SESSION));
    var body = new URLSearchParams({"f.req": JSON.stringify([[[rpc, JSON.stringify(payload), null, "generic"]]]),
                                    "at": page(FORM_TOKEN)});
    return fetch(location.origin + (page(BASE) || "/_/PhotosUi/") + "data/batchexecute?" + query, {
      method: "POST", body: body, credentials: "include", signal: AbortSignal.timeout(45000),
      headers: {"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8", "X-Same-Domain": "1"}
    }).then(function (r) {
      return r.text().then(function (text) {
        var line = text.split("\n").find(function (l) { return l.indexOf('"wrb.fr"') >= 0; });
        var answer = line ? JSON.parse(line)[0] : null;
        if (!r.ok || !answer || !answer[2]) throw new Error("Google refused the request (HTTP " + r.status + "). Reload its tab.");
        return {result: JSON.parse(answer[2])};
      });
    });
  }

  function keys(job) {
    var ok = Array.isArray(job.keys) && job.keys.length > 0 && job.keys.length <= 100 &&
      job.keys.every(function (k) { return typeof k === "string" && k; });
    if (!ok) throw new Error("Bad list of photos.");
    return job.keys;
  }

  function picture(address) {
    var url = new URL(address);
    if (url.protocol !== "https:" || !/\.googleusercontent\.com$/.test(url.hostname)) throw new Error("Not a Google picture.");
    return fetch(url.href, {credentials: "include", signal: AbortSignal.timeout(10000)}).then(function (r) {
      if (!r.ok) throw new Error("picture");
      return r.arrayBuffer();
    }).catch(function () {                 // the page may not read it (CORS); the extension may
      return new Promise(function (ok, fail) {
        var no = function () { fail(new Error("Google didn't send the picture.")); };
        GM_xmlhttpRequest({method: "GET", url: url.href, responseType: "arraybuffer", timeout: 30000,
          onload: function (r) { if (r.status === 200) ok(r.response); else no(); }, onerror: no, ontimeout: no, onabort: no});
      });
    });
  }

  function run(job) {
    if (job.account !== page(ACCOUNT)) throw new Error("The Google account in this tab changed.");
    if (job.op === "list") return google("lcxiM", [job.cursor || null, null, PAGE, null, 1, 1]);
    if (job.op === "picture") return picture(job.url);
    if (job.op === "trash") return google("XwAOJf", [null, 1, keys(job), 3]);
    if (job.op === "restore") return google("XwAOJf", [null, 3, keys(job), 2]);
    throw new Error("Unknown job.");
  }

  function next() {
    var account = page(FORM_TOKEN) ? page(ACCOUNT) : "";
    app("/bridge/poll", JSON.stringify({account: account})).then(function (r) {
      if (r.status === 401) { show("the pairing key is out of date. Install the script again from the app."); return 0; }
      if (r.status !== 200) throw new Error("poll");
      show(account ? "connected. Leave this tab open." : "sign in to Google Photos, then reload this tab.");
      var job = JSON.parse(r.responseText).job;
      if (!job) return account ? 1 : 5000;
      var answer = "/bridge/done/" + encodeURIComponent(job.id);
      return Promise.resolve().then(function () { return run(job); }).then(function (result) {
        return job.op === "picture" ? app(answer, new Blob([result]), "application/octet-stream")
                                             : app(answer, JSON.stringify(result));
      }, function (e) {
        return app(answer, JSON.stringify({error: String(e && e.message || "The request failed.")}));
      }).then(function () { return 1; });
    }).catch(function () { show("can't reach the app at " + APP + ". Is it running?"); return 5000; })
      .then(function (wait) { if (wait) setTimeout(next, wait); });
  }
  for (var i = 0; i < 3; i++) next();      // three at a time, so one slow picture doesn't hold up the rest
})();
