/* DIT Web — 无依赖交互脚本：动作切换 / 命令行预览 / 任务日志轮询 */
(function () {
  'use strict';
  var POLL_MS = 800, PREVIEW_MS = 250;
  var ACTIVE = { pending: true, running: true };
  var STATUS_TEXT = { pending: '排队中', running: '运行中', done: '已完成', failed: '失败', cancelled: '已取消' };

  function qs(selector) { return document.querySelector(selector); }

  function qsa(selector, root) {
    return Array.prototype.slice.call((root || document).querySelectorAll(selector));
  }

  /* 动作下拉：只替换主区，整页不刷新 */
  function initActionSelect() {
    var select = qs('#actionSelect');
    if (!select) { return; }
    select.addEventListener('change', function () {
      var url = '/x/form?command=' + encodeURIComponent(select.value)
        + '&kind=' + encodeURIComponent(select.getAttribute('data-kind') || '')
        + '&name=' + encodeURIComponent(select.getAttribute('data-name') || '');
      fetch(url).then(function (response) {
        return response.text();
      }).then(function (html) {
        var fresh = new DOMParser().parseFromString(html, 'text/html');
        var source = fresh.querySelector('.content');
        var current = qs('.content');
        if (!source || !current) { window.location.href = url; return; }
        current.innerHTML = source.innerHTML;
        document.title = fresh.title;
        window.history.replaceState(null, '', url);
        initActionSelect();
        initForm();
      }).catch(function () { window.location.href = url; });
    });
  }

  /* 表单：命令行预览 + 校验不通过时禁用运行 */
  function initForm() {
    var form = qs('#runForm');
    if (!form) { return; }
    var preview = qs('#cmdPreview'), button = qs('#runBtn'), timer = null;

    function payload() {
      var data = {};
      qsa('[name]', form).forEach(function (field) {
        var type = field.type;
        if (type === 'hidden' || type === 'submit' || type === 'button' || type === 'file') { return; }
        if ((type === 'checkbox' || type === 'radio') && !field.checked) { return; }
        if (field.getAttribute('data-multi')) {
          if (!data[field.name]) { data[field.name] = []; }
          if (String(field.value).trim() !== '') { data[field.name].push(field.value); }
        } else {
          data[field.name] = field.value;
        }
      });
      return data;
    }

    function refresh() {
      var body = JSON.stringify({ command: form.getAttribute('data-command'), form: payload() });
      fetch('/api/preview', { method: 'POST', body: body,
        headers: { 'Content-Type': 'application/json' } })
        .then(function (response) { return response.json(); })
        .then(function (result) {
          var line = result.text || '';
          if (line.indexOf('dit ') !== 0) { line = 'dit ' + line; }
          if (preview) { preview.textContent = line; }
          if (button) { button.disabled = !result.ok || (result.errors || []).length > 0; }
        }).catch(function () { /* 预览失败不阻塞提交 */ });
    }

    function schedule() {
      if (timer) { window.clearTimeout(timer); }
      timer = window.setTimeout(refresh, PREVIEW_MS);
    }

    form.addEventListener('input', schedule);
    form.addEventListener('change', schedule);
    form.addEventListener('submit', function () { if (timer) { window.clearTimeout(timer); } });
  }

  /* 多值行的增删 */
  function initRows() {
    document.addEventListener('click', function (event) {
      var form = qs('#runForm');
      var add = event.target.closest ? event.target.closest('.row-add') : null;
      if (add) {
        var rows = document.getElementById(add.getAttribute('data-rows'));
        var sample = rows ? rows.querySelector('.row') : null;
        if (!sample) { return; }
        var copy = sample.cloneNode(true);
        qsa('input', copy).forEach(function (field) { field.value = ''; });
        rows.appendChild(copy);
        var first = copy.querySelector('input');
        if (first) { first.focus(); }
      } else {
        var remove = event.target.closest ? event.target.closest('.row-del') : null;
        if (!remove) { return; }
        var row = remove.closest('.row');
        if (!row) { return; }
        var list = row.parentNode;
        if (list.querySelectorAll('.row').length <= 1) {
          qsa('input', row).forEach(function (field) { field.value = ''; });
        } else {
          list.removeChild(row);
        }
      }
      if (form) { form.dispatchEvent(new Event('input', { bubbles: true })); }
    });
  }

  /* 结果态：日志增量轮询 + 取消 + 返回 */
  function initJob() {
    var view = qs('#jobView');
    if (!view) { return; }
    var jobId = view.getAttribute('data-job');
    var status = view.getAttribute('data-status');
    var cursor = parseInt(view.getAttribute('data-cursor') || '0', 10) || 0;
    var log = qs('#job-log'), badge = qs('#jobState');
    var elapsed = qs('#jobElapsed'), cancel = qs('#cancelBtn'), back = qs('#backBtn');
    var timer = null, reloaded = false;

    if (cancel) {
      cancel.addEventListener('click', function () {
        cancel.disabled = true;
        fetch('/api/job/' + encodeURIComponent(jobId) + '/cancel', { method: 'POST' })
          .catch(function () { cancel.disabled = false; });
      });
    }
    if (back) {
      back.addEventListener('click', function () {
        if (window.history.length > 1) { window.history.back(); }
        else { window.location.href = '/'; }
      });
    }
    if (!ACTIVE[status]) { return; }

    function paint(data) {
      status = data.status || status;
      if (badge) {
        badge.className = 'job-state job-state-' + status;
        badge.textContent = STATUS_TEXT[status] || status;
      }
      if (elapsed && data.elapsed !== null && data.elapsed !== undefined) {
        elapsed.textContent = Number(data.elapsed).toFixed(1) + ' s';
      }
      if (log && data.lines && data.lines.length) {
        log.appendChild(document.createTextNode(data.lines.join('\n') + '\n'));
        log.scrollTop = log.scrollHeight;
      }
      if (typeof data.next === 'number') { cursor = data.next; }
      if (ACTIVE[status]) { return; }
      window.clearInterval(timer);
      if (cancel) { cancel.disabled = true; }
      if (status === 'done' && !reloaded) {
        reloaded = true;
        window.location.reload();
      }
    }

    timer = window.setInterval(function () {
      fetch('/api/job/' + encodeURIComponent(jobId) + '?since=' + cursor)
        .then(function (response) { return response.json(); })
        .then(paint)
        .catch(function () { window.clearInterval(timer); });
    }, POLL_MS);
  }

  function boot() { initActionSelect(); initForm(); initJob(); initRows(); }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
