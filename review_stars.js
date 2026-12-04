/* Explicit star decisions. Published revisions outrank stale browser snapshots. */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.DailyReviewStars = api;
})(globalThis, function () {
  "use strict";
  function create(data, stars, storage) {
    var key = "daily-review:stars:" + data.kind;
    var baseline = new Set(data.starred || []), revisions = data.star_revisions || {};
    var legacy = new Set(stars), actions = {}, conflicts = [], error = "";
    function revision(id) { return Number.isSafeInteger(revisions[id]) ? revisions[id] : 0; }
    function read() {
      try {
        var saved = JSON.parse(storage.getItem(key) || "{}"); actions = {};
        Object.keys(saved || {}).forEach(function (id) {
          var action = saved[id];
          if (action && action.id === id && typeof action.starred === "boolean" &&
              Number.isSafeInteger(action.previous) && action.previous >= 0) actions[id] = action;
        });
      } catch (_) { actions = {}; }
    }
    function refresh() {
      read(); stars.clear(); conflicts = [];
      baseline.forEach(function (id) { stars.add(id); });
      // Old queue stores contain whole snapshots. A published explicit
      // decision, including an unstar, must win over any of those arrays.
      legacy.forEach(function (id) { if (!Object.hasOwn(revisions, id)) stars.add(id); });
      Object.keys(actions).forEach(function (id) {
        var action = actions[id];
        if (action.previous < revision(id)) {
          if (action.starred !== baseline.has(id)) conflicts.push(id);
          return;
        }
        if (action.starred) stars.add(id); else stars.delete(id);
      });
    }
    refresh();
    return {
      key: key,
      refresh: refresh,
      record: function (id, value) {
        read();
        var previous = Math.max(revision(id), actions[id] ? actions[id].previous : 0);
        actions[id] = {id: id, starred: value, previous: previous};
        try { storage.setItem(key, JSON.stringify(actions)); error = ""; }
        catch (_) { error = "Star change could not be saved in this browser. Try again before leaving this page."; }
        legacy.delete(id); refresh();
      },
      changes: function () {
        read(); return Object.keys(actions).sort().filter(function (id) {
          return actions[id].previous >= revision(id);
        }).map(function (id) { return actions[id]; });
      },
      message: function () {
        return error || (conflicts.length ? conflicts.length +
          " older local star decision(s) were superseded by newer saved decisions. Click Star again to change them." : "");
      }
    };
  }
  return {create: create};
});
