/* Owner-written caption drafts, shared by the two static review pages. */
(function (root) {
  "use strict";
  function mount(options) {
    var D = options.data, sources = D.caption_sources || {};
    var key = "daily-review:caption-edits:" + D.kind, drafts = {}, cards = [];
    function recall() {
      try {
        var saved = JSON.parse(localStorage.getItem(key) || "{}");
        drafts = saved && typeof saved === "object" && !Array.isArray(saved) ? saved : {};
      } catch (_) { drafts = {}; }
    }
    function draft(id) {
      var value = drafts[id];
      return value && value.id === id && typeof value.title === "string" &&
        typeof value.was === "string" && Object.hasOwn(value, "previous") ? value : null;
    }
    function applied(value) {
      var source = sources[value.id], current = (D.caption_corrections || {})[value.id] || (source && source.previous);
      return !!(current && current.was === value.was && current.title === value.title);
    }
    function currentTitle(it) {
      var source = sources[it.id], fix = source && source.previous;
      return fix && (fix.was == null || fix.was === source.was) ? fix.title : (it.t || it.title || "");
    }
    function refresh() {
      cards = cards.filter(function (card) { return card.el.isConnected; });
      cards.forEach(function (card) {
        var value = draft(card.it.id), pending = value && !applied(value);
        card.el.querySelector(".t").textContent = pending ? value.title : currentTitle(card.it);
        card.badge.textContent = pending ? "Your caption edit" : "";
        card.badge.hidden = !pending;
        card.button.textContent = pending ? "Edit draft" : "Edit caption";
      });
      counter.textContent = Object.keys(drafts).filter(function (id) {
        var value = draft(id); return value && !applied(value);
      }).length + " caption edit(s) stored here. Hand over decisions to save any new changes.";
    }
    var style = document.createElement("style");
    style.textContent = '.caption-edit{margin:0 9px 9px;text-align:left}.caption-draft{font-size:11px;color:var(--star);padding:0 9px 8px}' +
      '#caption-dialog{width:min(720px,94vw);max-height:90dvh;overflow:auto}#caption-dialog .dlg{padding:20px}' +
      '#caption-dialog h2{margin:0 0 12px;font-size:20px}#caption-dialog p{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.5}' +
      '#caption-dialog .caption-label{display:block;font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);margin:14px 0 4px}' +
      '#caption-dialog textarea{display:block;width:100%;height:auto;min-height:96px;font:16px/1.5 system-ui,sans-serif;resize:vertical}' +
      '#caption-preview{font-size:20px;font-weight:600;line-height:1.4}#caption-count{font:12px ui-monospace,monospace}' +
      '#caption-error{color:var(--veto)}#caption-dialog .row{display:flex;flex-wrap:wrap;gap:8px;margin-top:18px}' +
      '#caption-drafts{font-size:12px;color:var(--muted);margin:8px 0}';
    document.head.appendChild(style);
    var counter = document.createElement("p"); counter.id = "caption-drafts";
    document.querySelector("header").appendChild(counter);
    var dialog = document.createElement("dialog"); dialog.id = "caption-dialog";
    dialog.innerHTML = '<form class="dlg"><h2>Edit caption</h2>' +
      '<span class="caption-label">Date shown separately</span><p id="caption-date"></p>' +
      '<span class="caption-label">Archive text</span><p id="caption-source"></p>' +
      '<span class="caption-label">Published caption</span><p id="caption-published"></p>' +
      '<p id="caption-conflict" role="status"></p>' +
      '<label class="caption-label" for="caption-text">Your caption</label>' +
      '<textarea id="caption-text" rows="3" required></textarea><p id="caption-count"></p>' +
      '<span class="caption-label">Preview</span><p id="caption-preview"></p>' +
      '<p>Omit a production date already shown separately. Keep dates that describe the subject, event or historical period.</p>' +
      '<p id="caption-error" role="alert"></p><p>Save keeps this edit in your browser. Use Hand over decisions to publish it with your votes.</p>' +
      '<div class="row"><button id="caption-save" type="submit">Save caption edit</button>' +
      '<button id="caption-discard" type="button">Discard local edit</button>' +
      '<button id="caption-cancel" type="button">Cancel</button></div></form>';
    document.body.appendChild(dialog);
    var input = dialog.querySelector("textarea"), active = null;
    function put(id, text) { dialog.querySelector("#" + id).textContent = text; }
    function preview() {
      var count = Array.from(input.value).length;
      put("caption-count", count + " / 120 characters");
      put("caption-preview", input.value);
      input.setCustomValidity(!input.value.trim() ? "Write a caption." : count > 120 ? "Use at most 120 characters." :
        /[<>\x00-\x1f\x7f]/.test(input.value) ? "Use plain, single-line text." : "");
    }
    input.addEventListener("input", preview);
    function open(it) {
      recall(); active = it;
      var source = sources[it.id], value = draft(it.id);
      if (!source) return;
      put("caption-source", source.was);
      put("caption-date", it.y || it.date || source.year || "Unknown");
      put("caption-published", currentTitle(it));
      var stale = value && (value.was !== source.was || JSON.stringify(value.previous) !== JSON.stringify(source.previous));
      put("caption-conflict", stale && !applied(value) ?
        "The archive text or published caption has changed since this draft. Compare the latest text above before saving again." : "");
      input.value = value && !applied(value) ? value.title : currentTitle(it);
      put("caption-error", ""); preview();
      dialog.querySelector("#caption-discard").hidden = !value || applied(value);
      dialog.showModal(); input.focus();
    }
    function persist(remove) {
      recall();
      var source = sources[active.id];
      if (remove) delete drafts[active.id];
      else drafts[active.id] = {id: active.id, was: source.was, title: input.value.trim(), previous: source.previous};
      try { localStorage.setItem(key, JSON.stringify(drafts)); }
      catch (_) { put("caption-error", "Browser storage is unavailable. Keep this text and try saving again; it has not been saved."); return; }
      dialog.close(); refresh(); options.changed();
    }
    dialog.querySelector("form").addEventListener("submit", function (event) {
      event.preventDefault(); preview(); if (input.reportValidity()) persist(false);
    });
    dialog.querySelector("#caption-discard").addEventListener("click", function () { persist(true); });
    dialog.querySelector("#caption-cancel").addEventListener("click", function () { dialog.close(); });
    window.addEventListener("storage", function (event) {
      if (event.key === key || event.key === null) { recall(); refresh(); options.changed(); }
    });
    recall(); refresh();
    return {
      attach: function (el, it) {
        if (!sources[it.id]) return;
        el.setAttribute("data-caption-id", it.id);
        var button = document.createElement("button"); button.type = "button"; button.className = "caption-edit";
        button.textContent = "Edit caption"; button.addEventListener("click", function () { open(it); });
        var badge = document.createElement("span"); badge.className = "caption-draft";
        el.appendChild(badge); el.appendChild(button);
        // Cards are attached to a fragment before entering the document.
        var value = draft(it.id), pending = value && !applied(value);
        el.querySelector(".t").textContent = pending ? value.title : currentTitle(it);
        badge.textContent = pending ? "Your caption edit" : ""; badge.hidden = !pending;
        if (pending) button.textContent = "Edit draft";
        cards.push({el: el, it: it, button: button, badge: badge});
      },
      pending: function () {
        recall(); return Object.keys(drafts).sort().map(draft).filter(function (value) { return value && !applied(value); });
      }
    };
  }
  root.DailyReviewCaptionEditor = {mount: mount};
})(globalThis);
