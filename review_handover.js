/* Direct handover for the two daily-review sites. No credentials in page data. */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.DailyReviewHandover = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";
  var REPOS = {"map-of-the-day": "map_of_the_day", "postcard-of-the-day": "postcard_of_the_day"};
  var OWNER = "nikokoren", AUTH_KEY = "daily-review:github-connection:v1", SESSION_KEY = "daily-review:github-session:v1";
  var TERMINAL = ["applied", "saved", "failed", "rejected"];
  function pendingBlock(block, baseline) {
    var result = {queue: block.queue};
    ["from", "to", "reviewed_to"].forEach(function (key) {
      if (typeof block[key] === "string") result[key] = block[key];
    });
    var banned = new Set(block.vetoed || []);
    result.vetoed = (block.vetoed || []).filter(function (id) { return !(baseline.vetoed || []).includes(id); }).sort();
    result.starred = (block.starred || []).filter(function (id) { return !banned.has(id) && !(baseline.starred || []).includes(id); }).sort();
    result.untranslate = (block.untranslate || []).filter(function (flag) {
      return !(baseline.flagged || []).includes(typeof flag === "string" ? flag : flag.id);
    }).sort(function (a,b) { return String(a.id || a).localeCompare(String(b.id || b)); });
    if (!result.vetoed.length && !result.starred.length && !result.untranslate.length &&
        (!result.reviewed_to || result.reviewed_to <= (baseline.reviewed_to || ""))) return null;
    return result;
  }
  function read(storage, key, fallback) {
    try { return JSON.parse(storage.getItem(key)) || fallback; } catch (_) { return fallback; }
  }
  function records(storage, key) {
    var data = read(storage, key, {}), valid = {};
    if (!data || typeof data !== "object" || Array.isArray(data)) return valid;
    Object.keys(data).forEach(function (fingerprint) {
      var item = data[fingerprint];
      if (/^[a-f0-9]{64}$/.test(fingerprint) && item && item.fingerprint === fingerprint &&
          typeof item.marker === "string" && /^daily-review-handover:[a-zA-Z0-9-]+$/.test(item.marker) &&
          typeof item.started === "string" && Number.isFinite(Date.parse(item.started)) &&
          ["sending", "uncertain", "queued"].concat(TERMINAL).includes(item.phase) &&
          (item.commentId === null || (Number.isSafeInteger(item.commentId) && item.commentId > 0))) valid[fingerprint] = item;
    });
    return valid;
  }
  function Client(kind, options) {
    options = options || {};
    if (!REPOS[kind]) throw new Error("This review queue is not configured for GitHub handover.");
    this.kind = kind; this.repo = REPOS[kind];
    this.fetch = options.fetch || globalThis.fetch.bind(globalThis);
    this.storage = options.storage;
    if (!this.storage) { try { this.storage = globalThis.localStorage; } catch (_) {} }
    this.session = options.sessionStorage;
    if (!this.session) { try { this.session = globalThis.sessionStorage; } catch (_) {} }
    this.crypto = options.crypto || globalThis.crypto;
    this.clock = options.clock || function () { return new Date(); };
    this.key = "daily-review:submissions:" + this.repo;
    this.base = "/repos/" + OWNER + "/" + this.repo + "/issues/1/comments";
    this.issueUrl = "https://github.com/" + OWNER + "/" + this.repo + "/issues/1";
    this.busy = false; this.verified = false;
    var auth = read(this.session, SESSION_KEY, read(this.storage, AUTH_KEY, {}));
    this.token = auth.login === OWNER && typeof auth.token === "string" ? auth.token : "";
  }
  Client.prototype.request = async function (path, method, data) {
    if (!this.token) throw new Error("Connect GitHub before handing over decisions.");
    if (path !== "/user" && !path.startsWith(this.base)) throw new Error("Unexpected GitHub destination.");
    var requestToken = this.token;
    var controller = new AbortController(), timer = setTimeout(function () { controller.abort(); }, 25000);
    try {
      var response = await this.fetch("https://api.github.com" + path, {
        method: method || "GET", credentials: "omit", redirect: "error", cache: "no-store",
        referrerPolicy: "no-referrer", signal: controller.signal,
        headers: {Accept: "application/vnd.github+json", Authorization: "Bearer " + requestToken,
          "Content-Type": "application/json", "X-GitHub-Api-Version": "2022-11-28"},
        body: data === undefined ? undefined : JSON.stringify(data)
      });
      if (!response.ok) {
        var details = {};
        try { details = await response.json(); } catch (_) {}
        var reason = details && typeof details.message === "string" ? details.message : "";
        var header = function (name) { return response.headers && response.headers.get ? response.headers.get(name) : null; };
        var requestId = header("X-GitHub-Request-Id");
        var diagnostic = requestId && /^[a-z0-9:.-]{1,100}$/i.test(requestId) && !requestId.includes(requestToken)
          ? " GitHub request ID: " + requestId + "." : "";
        function fail(message, code) {
          var failure = new Error(message + diagnostic);
          failure.safe = true; failure.status = response.status; failure.code = code;
          throw failure;
        }
        if (response.status === 401) { this.disconnect(); fail("GitHub connection expired. Connect again; your decisions are still kept.", "authentication"); }
        if (response.status === 403 || response.status === 429) {
          var retry = header("Retry-After"), remaining = header("X-RateLimit-Remaining");
          if (remaining === "0") {
            fail("GitHub's API rate limit is exhausted. Wait for it to reset, then hand over again. Your decisions are kept.", "rate_limit");
          }
          if (response.status === 429 || retry || /secondary rate limit|abuse detection|temporarily blocked|rate limit exceeded/i.test(reason)) {
            var delay = retry && /^\d+$/.test(retry) ? " Wait at least " + Math.min(Number(retry), 86400) + " seconds before retrying." : " Wait at least a minute before retrying.";
            fail("GitHub is temporarily limiting requests." + delay + " Your decisions are kept.", "rate_limit");
          }
          if (/issue is locked|conversation is locked|issue has been locked|conversation has been locked/i.test(reason)) {
            fail("GitHub says the review issue is locked. Unlock it on GitHub, then try again. Your decisions are kept.", "locked");
          }
          if (/repository.*archived|archived.*repository/i.test(reason)) {
            fail("GitHub says the repository is archived and cannot accept reviews. Your decisions are kept.", "archived");
          }
          if (/resource not accessible by personal access token|resource not accessible by integration|insufficient.*(scope|permission)/i.test(reason)) {
            fail("GitHub verified your account, but this token cannot access the review issue in " + this.repo + ". Edit the token: Repository access → Only select repositories → select both daily repositories; Permissions → add Issues read/write (Write includes read). Public repositories and Metadata alone are read-only. Then hand over again. Your decisions are kept.", "permissions");
          }
          // GitHub's JSON reason helps diagnose refusals without exposing headers
          // or the token. Rendered only as text, with credential patterns removed.
          var safeReason = reason.split(requestToken).join("[credential redacted]")
            .replace(/(?:github_pat_|gh[pousr]_)[a-z0-9_]+/gi, "[credential redacted]")
            .replace(/[\u0000-\u001f\u007f]/g, " ").slice(0, 240);
          fail("GitHub denied this request (HTTP " + response.status + "). " + (safeReason ? "Reason: " + safeReason + ". " : "")
            + "Check Issues read/write access for " + this.repo + ". Your decisions are kept.", "forbidden");
        }
        if (response.status === 404) fail("GitHub could not access the review issue. Check access to both repositories.", "not_found");
        if (response.status === 422) fail("GitHub could not accept this review. Your decisions are kept; use Export as a backup.", "invalid_review");
        fail("GitHub could not complete the request. Your decisions are kept.", "service");
      }
      return await response.json();
    } catch (error) {
      // Do not surface fetch diagnostics, headers, or credentials in the UI.
      if (error instanceof Error && error.safe === true) throw error;
      throw new Error("Could not confirm the GitHub request. Your decisions are kept; check the submission before retrying.");
    } finally { clearTimeout(timer); }
  };
  Client.prototype.disconnect = function () {
    this.token = ""; this.verified = false;
    try { this.storage.removeItem(AUTH_KEY); } catch (_) {}
    try { this.session.removeItem(SESSION_KEY); } catch (_) {}
  };
  Client.prototype.connect = async function (token, remember) {
    if (typeof token !== "string" || token.trim().length < 20 || /\s/.test(token.trim())) throw new Error("Enter a GitHub access token with Issues read/write access.");
    this.token = token.trim(); this.verified = false;
    try {
      var user = await this.request("/user");
      if (user.login !== OWNER) throw new Error("Connect as " + OWNER + ", the owner who can submit these reviews.");
      this.verified = true;
      try {
        this.storage.removeItem(AUTH_KEY); this.session.removeItem(SESSION_KEY);
        if (remember) this.storage.setItem(AUTH_KEY, JSON.stringify({login: OWNER, token: this.token}));
        else this.session.setItem(SESSION_KEY, JSON.stringify({login: OWNER, token: this.token}));
      } catch (_) { throw new Error("Connected on this page, but the browser could not keep the connection. Close this dialog to continue, or check browser storage settings."); }
    } catch (error) { if (!this.verified) this.disconnect(); throw error; }
  };
  Client.prototype.save = function (record) {
    var journal = records(this.storage, this.key);
    journal[record.fingerprint] = record;
    try { this.storage.setItem(this.key, JSON.stringify(journal)); }
    catch (_) { throw new Error("Browser storage is unavailable. Export a backup before handing over decisions."); }
    return record;
  };
  Client.prototype.latest = function () {
    var journal = Object.values(records(this.storage, this.key));
    return journal.sort(function (a,b) { return b.started.localeCompare(a.started); })[0] || null;
  };
  Client.prototype.comments = async function (record) {
    var since = new Date(Date.parse(record.started) - 120000).toISOString(), all = [];
    for (var page = 1; page <= 10; page++) {
      var rows = await this.request(this.base + "?since=" + encodeURIComponent(since) + "&per_page=100&page=" + page);
      if (!Array.isArray(rows)) throw new Error("GitHub returned an invalid comment list.");
      all = all.concat(rows);
      if (rows.length < 100) return all;
    }
    throw new Error("GitHub has too many recent comments to confirm this submission. Check its link before retrying.");
  };
  Client.prototype.status = async function (record) {
    if (!record || TERMINAL.includes(record.phase)) return record;
    var rows = await this.comments(record);
    if (!record.commentId) {
      var match = rows.find(function (comment) {
        return comment.user && comment.user.login === OWNER && typeof comment.body === "string" &&
          comment.body.includes("<!-- " + record.marker + " -->");
      });
      if (!match || !Number.isSafeInteger(match.id) || match.id <= 0) return record;
      record.commentId = match.id; record.phase = "queued";
      record.commentUrl = this.issueUrl + "#issuecomment-" + match.id;
    }
    for (var i = 0; i < rows.length; i++) {
      if (!rows[i].user || rows[i].user.login !== "github-actions[bot]") continue;
      var found = /<!-- daily-review-receipt (\{[^\n]*\}) -->/.exec(rows[i].body || "");
      if (!found) continue;
      try {
        var receipt = JSON.parse(found[1]);
        if (receipt.comment_id !== record.commentId || !TERMINAL.includes(receipt.state)) continue;
        record.phase = receipt.state;
        var prefix = "https://github.com/" + OWNER + "/" + this.repo + "/actions/runs/";
        if (typeof receipt.run_url === "string" && receipt.run_url.startsWith(prefix) && /^\d+$/.test(receipt.run_url.slice(prefix.length))) record.runUrl = receipt.run_url;
      } catch (_) {}
    }
    return this.save(record);
  };
  Client.prototype.submit = async function (block, baseline, options) {
    if (this.busy) throw new Error("A handover is already in progress.");
    this.busy = true;
    try {
      if (block.queue !== this.kind) throw new Error("This review belongs to a different queue.");
      if (!this.token) throw new Error("Connect GitHub before handing over decisions.");
      if (!this.verified) {
        var user = await this.request("/user");
        if (user.login !== OWNER) { this.disconnect(); throw new Error("Only " + OWNER + " can submit these reviews."); }
        this.verified = true;
      }
      var delta = pendingBlock(block, baseline || {});
      if (!delta) return null;
      var encoded = JSON.stringify(delta);
      if (!this.crypto || !this.crypto.subtle || !this.crypto.randomUUID) throw new Error("Open the hosted review page over HTTPS to submit directly, or use Export.");
      var bytes = await this.crypto.subtle.digest("SHA-256", new TextEncoder().encode(encoded));
      var fingerprint = Array.from(new Uint8Array(bytes), function (b) { return b.toString(16).padStart(2, "0"); }).join("");
      var existing = records(this.storage, this.key)[fingerprint];
      var record;
      if (existing && !["failed", "rejected"].includes(existing.phase)) {
        existing = await this.status(existing);
        if (existing.commentId || TERMINAL.includes(existing.phase) || !options || !options.retryUnconfirmed) return existing;
        // Retry only after an explicit user gesture and a fresh marker lookup.
        // If a very delayed response creates two comments, the importer unions
        // the same votes idempotently; it never duplicates or replaces decisions.
        existing.phase = "sending"; record = this.save(existing);
      } else {
        record = this.save({fingerprint: fingerprint, marker: "daily-review-handover:" + this.crypto.randomUUID(),
          started: this.clock().toISOString(), phase: "sending", commentId: null});
      }
      var body = "<!-- " + record.marker + " -->\n```queue\n" + JSON.stringify(delta, null, 1) + "\n```";
      if (body.length > 60000) { record.phase = "rejected"; this.save(record); throw new Error("This handoff is too large for a GitHub comment. Your decisions are kept; export a backup."); }
      try {
        var comment = await this.request(this.base, "POST", {body: body});
        if (!Number.isSafeInteger(comment.id) || comment.id <= 0) throw new Error("Invalid submission response");
        record.commentId = comment.id; record.commentUrl = this.issueUrl + "#issuecomment-" + comment.id; record.phase = "queued";
        if (typeof comment.created_at === "string" && Number.isFinite(Date.parse(comment.created_at))) record.started = comment.created_at;
        return this.save(record);
      } catch (error) {
        record.phase = error.status >= 400 && error.status < 500 ? "rejected" : "uncertain"; this.save(record);
        throw error;
      }
    } finally { this.busy = false; }
  };

  function mount(options) {
    var D = options.data, build = options.buildBlock, doc = document;
    var client = new Client(D.kind), busy = false, pending = false, timer = null, polls = 0, displayVersion = 0;
    var hand = doc.getElementById("hand"), connection = doc.getElementById("github-connect");
    var status = doc.getElementById("handover-status");
    var dialog = doc.createElement("dialog");
    dialog.id = "github-dialog";
    dialog.innerHTML = '<form class="dlg"><h2>Connect GitHub</h2>' +
      '<p>Submit reviews directly as nikokoren. The token must grant access to post comments.</p>' +
      '<ol><li>Under <b>Repository access</b>, choose <b>Only select repositories</b> and select ' +
      '<code>map_of_the_day</code> and <code>postcard_of_the_day</code>.</li>' +
      '<li>Under <b>Permissions</b>, add <b>Issues</b> and select <b>Write</b> or <b>Read and write</b>.</li></ol>' +
      '<p><b>Metadata</b> and <b>Public repositories</b> alone are read-only. Account verification does not check comment-writing permission.</p>' +
      '<p><a href="https://github.com/settings/personal-access-tokens/new?name=Daily%20review%20handover&amp;target_name=nikokoren&amp;issues=write" target="_blank" rel="noopener noreferrer">Create a token with Issues write access</a></p>' +
      '<label>GitHub token <input id="github-token" type="password" autocomplete="off" spellcheck="false" autocapitalize="none" style="width:100%;box-sizing:border-box"></label>' +
      '<p><label><input id="github-remember" type="checkbox"> Remember on this device</label><br><small>Choose this only on your own device. Otherwise the connection lasts for this tab.</small></p>' +
      '<p id="github-error" role="status" aria-live="polite"></p>' +
      '<div class="row"><button id="github-save" type="submit">Connect</button><button id="github-forget" type="button">Disconnect</button><button id="github-close" type="button">Close</button></div></form>';
    doc.body.appendChild(dialog);
    var input = doc.getElementById("github-token"), error = doc.getElementById("github-error"), save = doc.getElementById("github-save");
    function label() { connection.textContent = client.token ? "GitHub account connected" : "Connect GitHub"; }
    function text(message, record) {
      status.textContent = message + " ";
      if (record) {
        var a = doc.createElement("a"); a.textContent = "View on GitHub"; a.href = client.issueUrl + (Number.isSafeInteger(record.commentId) ? "#issuecomment-" + record.commentId : "");
        var runPrefix = "https://github.com/" + OWNER + "/" + client.repo + "/actions/runs/";
        if (typeof record.runUrl === "string" && record.runUrl.startsWith(runPrefix) && /^\d+$/.test(record.runUrl.slice(runPrefix.length))) a.href = record.runUrl;
        a.target = "_blank"; a.rel = "noopener noreferrer"; status.appendChild(a);
      }
      if (record && ["uncertain", "sending"].includes(record.phase) && !record.commentId) {
        var retry = doc.createElement("button"); retry.type = "button"; retry.textContent = "Retry submission";
        retry.addEventListener("click", function () { submit(true); }); status.appendChild(retry);
      }
    }
    function show(record) {
      if (!record) { text("No new decisions to hand over."); return; }
      var messages = {sending: "Checking submission…", uncertain: "Submission could not be confirmed. Check GitHub before trying again; decisions are kept.",
        queued: "Submitted. Waiting for the feed checks and save…", applied: "Saved. Feed and review pages rebuilt; publication requested.",
        saved: "Decisions saved, but a follow-up step failed. See GitHub for details.",
        rejected: "Review was rejected. Your decisions are kept; see GitHub for details.",
        failed: "Review processing failed. Your decisions are kept. Hand over again to retry."};
      text(messages[record.phase] || "Checking submission…", record);
      clearTimeout(timer);
      if (!TERMINAL.includes(record.phase) && client.token && polls++ < 60) timer = setTimeout(function () { check(record); }, 10000);
    }
    async function check(record) {
      var version = displayVersion;
      try { var result = await client.status(record); if (version === displayVersion) show(result); }
      catch (err) { if (version === displayVersion) { text(err.message, record); label(); } }
    }
    async function submit(retryUnconfirmed) {
      if (busy) return;
      busy = true; hand.disabled = true; polls = 0; var version = ++displayVersion; clearTimeout(timer); text("Submitting decisions…");
      try { var result = await client.submit(build(), D, {retryUnconfirmed: retryUnconfirmed === true}); if (version === displayVersion) show(result); }
      catch (err) { if (version === displayVersion) { text(err.message, client.latest()); label(); } }
      finally { busy = false; hand.disabled = false; }
    }
    function open(willSubmit) {
      pending = willSubmit; error.textContent = ""; input.value = "";
      save.textContent = willSubmit ? "Connect and submit" : "Connect";
      doc.getElementById("github-forget").hidden = !client.token;
      dialog.showModal(); input.focus();
    }
    connection.addEventListener("click", function () { open(false); });
    hand.addEventListener("click", function () { if (!client.token) open(true); else submit(); });
    dialog.querySelector("form").addEventListener("submit", async function (event) {
      event.preventDefault(); save.disabled = true; error.textContent = "Connecting…";
      try {
        await client.connect(input.value, doc.getElementById("github-remember").checked);
        input.value = ""; label(); dialog.close();
        if (pending) { pending = false; await submit(); }
        else { text("GitHub account verified. Hand over decisions when your review is ready."); var latest = client.latest(); if (latest) check(latest); }
      } catch (err) { input.value = ""; error.textContent = err.message; label(); }
      finally { save.disabled = false; }
    });
    doc.getElementById("github-close").addEventListener("click", function () { pending = false; input.value = ""; dialog.close(); });
    dialog.addEventListener("cancel", function () { pending = false; input.value = ""; });
    doc.getElementById("github-forget").addEventListener("click", function () {
      client.disconnect(); ++displayVersion; clearTimeout(timer); input.value = ""; pending = false; label(); dialog.close(); text("GitHub disconnected. Your review decisions are still kept.");
    });
    globalThis.addEventListener("storage", function (event) {
      if (event.key !== AUTH_KEY) return;
      try { client.session.removeItem(SESSION_KEY); } catch (_) {}
      var auth = read(client.storage, AUTH_KEY, {});
      client.token = auth.login === OWNER && typeof auth.token === "string" ? auth.token : "";
      client.verified = false;
      if (!client.token) { ++displayVersion; clearTimeout(timer); }
      label();
    });
    client.changed = function () { ++displayVersion; clearTimeout(timer); text("Decisions changed. Hand over when your review is ready."); };
    label(); var latest = client.latest();
    if (latest) {
      if (latest.phase === "applied" || latest.phase === "saved") text("Your last handoff was saved. New decisions need to be handed over.", latest);
      else if (client.token) check(latest); else show(latest);
    }
    return client;
  }
  return {Client: Client, pendingBlock: pendingBlock, mount: mount};
});
