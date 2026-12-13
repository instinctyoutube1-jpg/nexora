/* نيكسورا — واجهة المتصفح. كل اللي بيوصل من السيرفر بيتعرض كنص، مش HTML. */
(function () {
  "use strict";

  var TOKEN = (document.querySelector('meta[name="nexora-token"]') || {}).content || "";
  var el = {
    app: document.getElementById("app"),
    roles: document.getElementById("roles"),
    provider: document.getElementById("provider"),
    model: document.getElementById("model"),
    hint: document.getElementById("provider-hint"),
    sandbox: document.getElementById("sandbox"),
    roleName: document.getElementById("role-name"),
    roleBadge: document.getElementById("role-badge"),
    roleModel: document.getElementById("role-model"),
    banner: document.getElementById("banner"),
    messages: document.getElementById("messages"),
    form: document.getElementById("composer"),
    input: document.getElementById("input"),
    send: document.getElementById("send"),
    reset: document.getElementById("reset"),
    menu: document.getElementById("menu"),
    scrim: document.getElementById("scrim"),
    toast: document.getElementById("toast"),
    pill: document.getElementById("new-pill")
  };

  var state = null;
  var lastVersion = -1;
  var pollTimer = null;
  var busyPosting = false;
  var toastTimer = null;
  var providerSignature = "";
  var modelSignature = "";

  /* ---------------- التمرير ----------------
     إحنا بنمشي مع الرسائل الجديدة بس لو هو أصلًا قريب من آخر الشات. لو طلع فوق
     يقرا حاجة، مبنخطفوش: بنعرض له زر «رسالة جديدة» وهو ينزل بنفسه.
     القياس من مسافة القاع (مش من نسخة الرد) عشان الزيادة في طول بلوك — زي كارت
     تحديث بيكبر — تفضل متتابعة. */
  var nearBottom = true;
  var hasRendered = false;
  var forceJump = false;
  var lastRoleId = "";
  var lastMessageId = null;
  var followTarget = null;
  var busySince = 0;
  var tickTimer = null;
  var NEAR_PX = 120;

  function distanceFromBottom() {
    var box = el.messages;
    return box.scrollHeight - box.scrollTop - box.clientHeight;
  }

  function hidePill() {
    if (el.pill) { el.pill.hidden = true; }
  }

  function showPill() {
    if (el.pill) { el.pill.hidden = false; }
  }

  function scrollToBottom(behavior) {
    var box = el.messages;
    followTarget = behavior === "smooth" ? Math.max(0, box.scrollHeight - box.clientHeight) : null;
    if (typeof box.scrollTo === "function") {
      box.scrollTo({ top: box.scrollHeight, behavior: behavior || "smooth" });
    } else {
      box.scrollTop = box.scrollHeight;
    }
    if (behavior !== "smooth") { hidePill(); }
  }

  function messageKey(prefix, message, index) {
    return [prefix, index, message.role || "", message.ts || "",
            message.error ? "1" : "0",
            (message.text || "").length, message.text || "",
            (message.results || []).length, (message.audio || []).length].join("|");
  }

  /* الرسم التفاضلي: بنلمس بس اللي اتغير. زمان كان الرسم بيمسح القايمة كلها
     كل ٢.٥ ثانية، وده كان بيرجّع التمرير لفوق ويخلّي الشات مبيتبعش الجديد. */
  function syncList(items) {
    var box = el.messages;
    var existing = Array.prototype.slice.call(box.children);
    for (var i = 0; i < items.length; i++) {
      var node = existing[i];
      if (node && node.getAttribute("data-key") === items[i].key) { continue; }
      var fresh = items[i].build();
      fresh.setAttribute("data-key", items[i].key);
      if (node) { box.replaceChild(fresh, node); } else { box.appendChild(fresh); }
    }
    while (box.children.length > items.length) { box.removeChild(box.lastChild); }
  }

  function startTicker() {
    if (tickTimer) { return; }
    tickTimer = setInterval(function () {
      var stage = el.messages.querySelector(".typing .stage");
      if (!stage) { return; }
      var seconds = Math.max(0, Math.round((Date.now() - busySince) / 1000));
      stage.textContent = (state && state.stage ? state.stage : "بيفكر…") + " · " + seconds + " ث";
    }, 1000);
  }

  function stopTicker() {
    clearInterval(tickTimer);
    tickTimer = null;
    busySince = 0;
  }

  var EXAMPLES = [
    "نزّل أغنية Shape of You",
    "قولي «Buongiorno, come stai?» بصوت إيطالي",
    "غيّر الصوت لراجل",
    "رتّب فولدر Downloads"
  ];

  function api(path, body) {
    var options = { headers: { "X-Nexora-Token": TOKEN } };
    if (body !== undefined) {
      options.method = "POST";
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    return fetch(path, options).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        return { ok: res.ok, data: data };
      });
    }).catch(function () {
      return { ok: false, data: { error: "مش قادر أوصل لنيكسورا. البرنامج لسه شغال في الطرفية؟" } };
    });
  }

  function showToast(text) {
    if (!text) { return; }
    el.toast.textContent = text;
    el.toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.toast.hidden = true; }, 4200);
  }

  function fmtTime(ts) {
    if (!ts) { return ""; }
    var d = new Date(ts * 1000);
    return d.toLocaleTimeString("ar-EG", { hour: "2-digit", minute: "2-digit" });
  }

  /* ---------------- الرسم ---------------- */

  function badge(role, big) {
    var span = document.createElement("span");
    span.className = "badge" + (big ? " big" : "");
    var name = (role.name || "?").trim();
    span.textContent = name.charAt(0);
    var hue = 0;
    var seed = String(role.id || name);
    for (var i = 0; i < seed.length; i++) { hue = (hue * 31 + seed.charCodeAt(i)) % 360; }
    span.style.setProperty("--hue", hue);
    return span;
  }

  function renderRoles(data) {
    el.roles.textContent = "";
    data.roles.forEach(function (role) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "role" + (role.active ? " active" : "");
      button.dataset.role = role.id;

      var name = document.createElement("span");
      name.className = "name";
      name.textContent = role.name;

      button.appendChild(badge(role, false));
      button.appendChild(name);
      button.addEventListener("click", function () { switchRole(role.id); });
      el.roles.appendChild(button);
    });
  }

  function renderProvider(data) {
    var info = data.provider;
    var signature = info.options.map(function (o) { return o.name + ":" + o.ready; }).join("|");
    if (signature !== providerSignature) {
      providerSignature = signature;
      el.provider.textContent = "";
      info.options.forEach(function (option) {
        var opt = document.createElement("option");
        opt.value = option.name;
        opt.textContent = option.label + (option.ready ? "" : " — ناقص مفتاح");
        el.provider.appendChild(opt);
      });
    }
    el.provider.value = info.selected || info.name;

    var auto = info.mode === "auto";
    var signature = info.name + "|" + info.models.join(",") + "|" + (auto ? "auto" : "manual");
    if (signature !== modelSignature) {
      modelSignature = signature;
      el.model.textContent = "";
      if (auto) {
        // في التلقائي نيكسورا هو اللي بيختار الموديل، فمفيش داعي تختار انت.
        var autoOption = document.createElement("option");
        autoOption.value = "";
        autoOption.textContent = "بيختار لوحده حسب المهمة";
        el.model.appendChild(autoOption);
      } else {
        if (!info.models.length) {
          var empty = document.createElement("option");
          empty.value = "";
          empty.textContent = "اختار موديل…";
          el.model.appendChild(empty);
        }
        info.models.forEach(function (model) {
          var opt = document.createElement("option");
          opt.value = model;
          opt.textContent = model;
          el.model.appendChild(opt);
        });
        var custom = document.createElement("option");
        custom.value = "__custom__";
        custom.textContent = "✎ موديل تاني…";
        el.model.appendChild(custom);
      }
    }
    el.model.disabled = auto;
    if (!auto) { el.model.value = info.model || (info.models[0] || ""); }

    var active = info.options.filter(function (o) { return o.name === info.name; })[0];
    if (!data.has_key) {
      el.hint.textContent = "مفيش مفتاح API متظبط — حطه في .env وشغّل نيكسورا تاني.";
      el.hint.className = "hint warn";
    } else if (active && !active.ready) {
      el.hint.textContent = "المزود ده ناقص مفتاح في .env.";
      el.hint.className = "hint warn";
    } else if (auto) {
      el.hint.textContent = "تلقائي: بيختار المزود والموديل حسب نوع المهمة (كود، ترجمة، تحليل، محادثة، إبداع). عايز تختار بنفسك؟ بدّل من القايمة دي.";
      el.hint.className = "hint";
    } else {
      el.hint.textContent = info.model ? "" : "مفيش موديل متحدد.";
      el.hint.className = "hint";
    }
    el.sandbox.textContent = data.sandbox || "";
  }

  function withToken(url) {
    return url + (url.indexOf("?") >= 0 ? "&" : "?") + "t=" + encodeURIComponent(TOKEN);
  }

  function audioLabel(clip, body) {
    var text = String(clip.text || "").trim();
    // لو الجملة ظاهرة في نص الرسالة، مش بنكررها تحت المشغّل.
    if (text && String(body || "").indexOf(text) === -1) { return "🔊 " + text; }
    return "🔊 الصوت";
  }

  function audioNode(clip, body) {
    var row = document.createElement("div");
    row.className = "audio";
    var label = document.createElement("span");
    label.className = "audio-label";
    label.textContent = audioLabel(clip, body);
    var player = document.createElement("audio");
    player.controls = true;
    player.preload = "metadata";
    player.src = withToken(clip.url);
    row.appendChild(label);
    row.appendChild(player);
    return row;
  }

  function systemNode(message) {
    var wrap = document.createElement("div");
    wrap.className = "msg system";
    var note = document.createElement("p");
    note.className = "note";
    note.textContent = message.text;
    wrap.appendChild(note);
    return wrap;
  }

  function messageNode(message) {
    if (message.role === "system") { return systemNode(message); }
    var wrap = document.createElement("div");
    wrap.className = "msg " + (message.role === "user" ? "user" : "nexora") + (message.error ? " error" : "");

    var bubble = document.createElement("div");
    bubble.className = "bubble";

    if (message.text) {
      // الرد نفسه بيتقري في الفقاعة على طول، وبينقسم فقرات عشان يبان مقروء.
      String(message.text).split(/\n{2,}/).forEach(function (block) {
        var text = document.createElement("p");
        text.textContent = block;
        bubble.appendChild(text);
      });
    }

    if (message.audio && message.audio.length) {
      message.audio.forEach(function (clip) {
        bubble.appendChild(audioNode(clip, message.text));
      });
    }

    if (message.results && message.results.length) {
      var details = document.createElement("details");
      details.className = "results";
      // التشخيص بيفضل مقفول دايمًا: جواه مسارات ومخرجات أدوات.
      var summary = document.createElement("summary");
      summary.textContent = "تفاصيل التنفيذ (" + message.results.length + ")";
      var pre = document.createElement("pre");
      pre.dir = "auto";
      pre.textContent = message.results.join("\n\n");
      details.appendChild(summary);
      details.appendChild(pre);
      bubble.appendChild(details);
    }

    wrap.appendChild(bubble);

    var time = document.createElement("time");
    time.textContent = fmtTime(message.ts);
    wrap.appendChild(time);
    return wrap;
  }

  // الحقول المنظّمة بتيجي من نيكسورا نفسه (مش بتقطيع كلام): بنعرضها زي ما هي.
  var APPROVAL_FIELDS = {
    path: "المسار",
    added: "أسطر مضافة",
    removed: "أسطر متشالة",
    before_sha: "بصمة الملف قبل",
    after_sha: "بصمة الملف بعد",
    before_size: "حجم قبل (بايت)",
    after_size: "حجم بعد (بايت)",
    expires_in: "الموافقة صالحة (ثانية)",
    digest: "البصمة",
    version: "النسخة",
    source: "المصدر",
    release: "الملف",
    kind: ""
  };

  function approvalFields(fields) {
    var box = document.createElement("div");
    box.className = "approval-fields";
    Object.keys(fields || {}).forEach(function (key) {
      var value = fields[key];
      if (value === null || value === undefined || value === "") { return; }
      var label = APPROVAL_FIELDS.hasOwnProperty(key) ? APPROVAL_FIELDS[key] : key;
      if (!label) { return; }
      if (key === "diff") {
        var diff = document.createElement("pre");
        diff.className = "approval-diff";
        diff.dir = "auto";
        diff.textContent = String(value);
        box.appendChild(diff);
        return;
      }
      var row = document.createElement("div");
      row.className = "approval-field";
      var name = document.createElement("span");
      name.className = "approval-field-name";
      name.textContent = label;
      var text = document.createElement("span");
      text.className = "approval-field-value";
      text.textContent = String(value);
      row.appendChild(name);
      row.appendChild(text);
      box.appendChild(row);
    });
    return box;
  }

  function approvalNode(pending) {
    var card = document.createElement("div");
    card.className = "approval";

    var head = document.createElement("div");
    head.className = "approval-head";
    head.textContent = "⚠ " + (pending.title || "محتاج موافقتك");

    var pre = document.createElement("pre");
    pre.dir = "auto";
    pre.textContent = pending.body || "";

    var actions = document.createElement("div");
    actions.className = "approval-actions";

    var ok = document.createElement("button");
    ok.type = "button";
    ok.className = "btn ok";
    ok.textContent = "موافق";
    ok.addEventListener("click", function () { approve(pending.id, true, ok); });

    var no = document.createElement("button");
    no.type = "button";
    no.className = "btn no";
    no.textContent = "إلغاء";
    no.addEventListener("click", function () { approve(pending.id, false, no); });

    actions.appendChild(ok);
    actions.appendChild(no);
    card.appendChild(head);
    card.appendChild(pre);
    if (pending.fields && Object.keys(pending.fields).length) {
      card.appendChild(approvalFields(pending.fields));
    }
    card.appendChild(actions);
    return card;
  }

  function typingNode() {
    var wrap = document.createElement("div");
    wrap.className = "msg nexora";
    var bubble = document.createElement("div");
    bubble.className = "bubble typing";
    var dots = document.createElement("span");
    dots.className = "dots";
    for (var i = 0; i < 3; i++) { dots.appendChild(document.createElement("i")); }
    var stage = document.createElement("span");
    stage.className = "stage";
    stage.textContent = state && state.stage ? state.stage : "بيفكر…";
    bubble.appendChild(dots);
    bubble.appendChild(stage);
    wrap.appendChild(bubble);
    return wrap;
  }

  function welcomeNode() {
    var box = document.createElement("div");
    box.className = "welcome";

    var orb = document.createElement("div");
    orb.className = "orb";
    orb.appendChild(document.createElement("span"));

    var title = document.createElement("h2");
    title.textContent = "تحت أمرك";

    var text = document.createElement("p");
    text.textContent = "اكتب اللي عايزه وأنا هنفذه على جهازك. أي حاجة بتغيّر ملف أو تشغّل أمر مش هتتنفذ غير لما تدوس موافق.";

    var chips = document.createElement("div");
    chips.className = "chips";
    EXAMPLES.forEach(function (example) {
      var chip = document.createElement("button");
      chip.type = "button";
      chip.className = "chip";
      chip.textContent = example;
      chip.addEventListener("click", function () {
        el.input.value = example;
        el.input.focus();
        autoGrow();
      });
      chips.appendChild(chip);
    });

    box.appendChild(orb);
    box.appendChild(title);
    box.appendChild(text);
    box.appendChild(chips);
    return box;
  }

  function render() {
    if (!state) { return; }
    renderRoles(state);
    renderProvider(state);

    var role = state.roles.filter(function (r) { return r.active; })[0] || {};
    el.roleName.textContent = role.name || "نيكسورا";
    el.roleBadge.textContent = "";
    el.roleBadge.appendChild(badge(role, true));
    var route = state.route || {};
    if (route.text) {
      // مين رد فعلاً وليه: "كود ← gemini-3.8-flash".
      el.roleModel.textContent = route.text;
      el.roleModel.title = route.why || "";
    } else {
      el.roleModel.textContent = state.provider.label + (state.provider.model ? " · " + state.provider.model : "");
      el.roleModel.title = "";
    }

    if (!state.has_key) {
      el.banner.hidden = false;
      el.banner.textContent = "مفيش مفتاح API متظبط. افتح ملف .env جنب المشروع وحط مفتاحك (الخطوات في README_AR.md)، وبعدها اقفل نيكسورا وشغّله تاني.";
    } else {
      el.banner.hidden = true;
    }

    var items = [];
    if (!state.messages.length && !state.busy) {
      items.push({ key: "welcome", build: welcomeNode });
    } else {
      state.messages.forEach(function (message, index) {
        items.push({
          key: messageKey("m", message, index),
          build: function () { return messageNode(message); }
        });
      });
      if (state.pending) {
        items.push({
          key: "approval|" + state.pending.id,
          build: function () { return approvalNode(state.pending); }
        });
      }
      if (state.busy && !state.pending) {
        items.push({ key: "typing|" + (state.stage || ""), build: typingNode });
      }
    }

    // تبديل الموظف أو محادثة جديدة: قفزة فورية لآخر الشات من غير أنيميشن.
    var activeId = role.id || "";
    if (activeId !== lastRoleId) { lastRoleId = activeId; forceJump = true; }

    syncList(items);

    var latest = state.messages[state.messages.length - 1];
    var latestId = latest ? latest.id : null;
    var grew = latestId !== null && latestId !== lastMessageId;
    lastMessageId = latestId;

    if (!hasRendered || forceJump) {
      hasRendered = true;
      forceJump = false;
      nearBottom = true;
      scrollToBottom("instant");
    } else if (nearBottom) {
      // متابع: رسالة جديدة، أو بلوك بيكبر (كارت تحديث/تفاصيل) — بنفضل في القاع.
      // وانت شغال بنقفز فورًا: الناعم وقت الكتابة كان بيتخانق مع سكرول المستخدم.
      scrollToBottom(state.busy ? "instant" : "smooth");
    } else if (grew) {
      showPill();
    }

    // سطر متحرك: لو الرد خد أكتر من ثانية، العدّاد بيمشي قدامه في الشات
    // (مش سايبينه على «جاري تحديث نيكسورا» وهو واقف).
    if (state.busy && !busySince) { busySince = Date.now(); startTicker(); }
    if (!state.busy) { stopTicker(); }

    el.send.disabled = state.busy;
  }

  /* ---------------- التحديث ---------------- */

  function schedule() {
    clearTimeout(pollTimer);
    var delay = state && state.busy ? 700 : 2500;
    pollTimer = setTimeout(refresh, delay);
  }

  function applyState(next) {
    state = next;
    if (next.version !== lastVersion) {
      lastVersion = next.version;
      render();
    }
  }

  function refresh() {
    return api("/api/state").then(function (result) {
      if (result.ok && result.data && result.data.version !== undefined) {
        applyState(result.data);
      } else if (result.data && result.data.error) {
        showToast(result.data.error);
      }
      schedule();
    });
  }

  function post(path, body) {
    return api(path, body).then(function (result) {
      if (result.data && result.data.state) { applyState(result.data.state); }
      if (!result.ok) { showToast((result.data && result.data.error) || "حصلت مشكلة."); }
      schedule();
      return result;
    });
  }

  /* ---------------- الأفعال ---------------- */

  function send() {
    var text = el.input.value.trim();
    if (!text || busyPosting || (state && state.busy)) { return; }
    busyPosting = true;
    el.input.value = "";
    autoGrow();
    // طلبه هو: ننزل معاه للقاع مهما كان قاعد فوق.
    nearBottom = true;
    hidePill();
    post("/api/send", { text: text }).then(function () { busyPosting = false; el.input.focus(); });
  }

  function approve(id, ok) {
    post("/api/approve", { id: id, approve: ok });
  }

  function switchRole(roleId) {
    if (state && state.busy) { showToast("استنى لما يخلص الرد الحالي."); return; }
    closeNav();
    post("/api/role", { role: roleId });
  }

  function autoGrow() {
    el.input.style.height = "auto";
    el.input.style.height = Math.min(el.input.scrollHeight, 180) + "px";
  }

  function openNav() {
    el.app.classList.add("nav-open");
    el.scrim.hidden = false;
  }

  function closeNav() {
    el.app.classList.remove("nav-open");
    el.scrim.hidden = true;
  }

  /* ---------------- الأحداث ---------------- */

  el.form.addEventListener("submit", function (event) {
    event.preventDefault();
    send();
  });

  el.messages.addEventListener("scroll", function () {
    if (followTarget !== null) {
      if (Math.abs(el.messages.scrollTop - followTarget) <= 2) { followTarget = null; }
      else { return; }
    }
    nearBottom = distanceFromBottom() < NEAR_PX;
    if (nearBottom) { hidePill(); }
  }, { passive: true });

  function interruptFollow() {
    if (followTarget === null) { return; }
    followTarget = null;
    el.messages.scrollTo({ top: el.messages.scrollTop, behavior: "instant" });
    nearBottom = distanceFromBottom() < NEAR_PX;
  }

  ["wheel", "touchstart", "pointerdown"].forEach(function (name) {
    el.messages.addEventListener(name, interruptFollow, { passive: true });
  });
  el.messages.addEventListener("keydown", interruptFollow);
  if (typeof ResizeObserver === "function") {
    var growthObserver = new ResizeObserver(function () {
      if (hasRendered && nearBottom && distanceFromBottom() > 2) {
        scrollToBottom(state && state.busy ? "instant" : "smooth");
      }
    });
    var listObserver = new MutationObserver(function () {
      growthObserver.disconnect();
      growthObserver.observe(el.messages);
      Array.prototype.forEach.call(el.messages.children, function (node) { growthObserver.observe(node); });
    });
    listObserver.observe(el.messages, { childList: true });
  }

  if (el.pill) {
    el.pill.addEventListener("click", function () {
      nearBottom = true;
      scrollToBottom("smooth");
      hidePill();
    });
  }

  window.addEventListener("resize", function () {
    if (nearBottom) { scrollToBottom("instant"); }
  });

  el.input.addEventListener("input", autoGrow);
  el.input.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      send();
    }
  });

  el.provider.addEventListener("change", function () {
    // "auto" = رجوع للتوجيه التلقائي، وأي مزود تاني = اختيار يدوي بيكسب.
    post("/api/provider", { provider: el.provider.value, model: null });
  });

  el.model.addEventListener("change", function () {
    var value = el.model.value;
    if (value === "__custom__") {
      var typed = window.prompt("اسم الموديل زي ما هو مكتوب عند المزود:", state.provider.model || "");
      if (!typed) { render(); return; }
      value = typed.trim();
    }
    post("/api/provider", { provider: state.provider.name, model: value });
  });

  el.reset.addEventListener("click", function () {
    if (!window.confirm("تبدأ محادثة جديدة مع الموظف ده؟ الكلام القديم هيتمسح من الشات.")) { return; }
    post("/api/reset", {});
  });

  el.menu.addEventListener("click", function () {
    if (el.app.classList.contains("nav-open")) { closeNav(); } else { openNav(); }
  });
  el.scrim.addEventListener("click", closeNav);

  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) { refresh(); }
  });

  refresh();
})();
