/*
 * Drag the height grip of an interactive figure and report what moved.
 *
 * The grip only exists while a plotly frame is on screen. It used to collapse to
 * zero height because the workspace column is a flex container and a shrinkable
 * item has no room there, which no source level check can see: this script drives
 * a real mouse over the real layout.
 *
 * Usage: node resize.cjs <base-url> <picked-xvg> <chrome-executable>
 * Prints one JSON object on the last line of stdout.
 */
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");

const [, , baseUrl, xvgPath, chromePath] = process.argv;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function freePort() {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.listen(0, "127.0.0.1", () => {
      const port = server.address().port;
      server.close(() => resolve(port));
    });
  });
}

/* Card and frame heights, the grip geometry and the saved value. */
const READ_STATE = `(function () {
  var card = document.getElementById('chartCard');
  var frame = document.getElementById('chartFrame');
  var grip = document.getElementById('chartResizer');
  if (!card || !grip) { return null; }
  var box = grip.getBoundingClientRect();
  return {
    card: Math.round(card.getBoundingClientRect().height),
    frame: frame ? Math.round(frame.getBoundingClientRect().height) : 0,
    gripHidden: grip.hidden,
    gripHeight: Math.round(box.height),
    inline: card.style.height || '',
    saved: sessionStorage.getItem('dit.web.chartHeight'),
    point: {
      x: Math.round(box.left + box.width / 2),
      y: Math.round(box.top + box.height / 2),
    },
  };
})()`;

async function main() {
  const debugPort = await freePort();
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "dit-resize-profile-"));
  const chrome = spawn(
    chromePath,
    [
      "--headless=new",
      "--disable-gpu",
      "--no-first-run",
      "--no-default-browser-check",
      `--user-data-dir=${profile}`,
      `--remote-debugging-port=${debugPort}`,
      "about:blank",
    ],
    { stdio: "ignore" }
  );

  let target = null;
  for (let attempt = 0; attempt < 80 && !target; attempt += 1) {
    await sleep(250);
    try {
      const list = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
      target = list.find((entry) => entry.type === "page") || null;
    } catch (error) {
      /* the debugging endpoint is not up yet */
    }
  }
  if (!target) {
    throw new Error("chrome did not expose a page target");
  }

  const socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve) => socket.addEventListener("open", resolve));

  let nextId = 0;
  const pending = new Map();
  socket.addEventListener("message", (event) => {
    const message = JSON.parse(event.data);
    const resolve = pending.get(message.id);
    if (resolve) {
      pending.delete(message.id);
      resolve(message);
    }
  });
  const send = (method, params = {}) =>
    new Promise((resolve) => {
      const id = (nextId += 1);
      pending.set(id, resolve);
      socket.send(JSON.stringify({ id, method, params }));
    });
  const evaluate = async (expression) => {
    const answer = await send("Runtime.evaluate", {
      expression,
      returnByValue: true,
      awaitPromise: true,
    });
    const failure = answer.result && answer.result.exceptionDetails;
    if (failure) {
      throw new Error(failure.exception && failure.exception.description
        ? failure.exception.description
        : "evaluation failed");
    }
    return answer.result && answer.result.result ? answer.result.result.value : undefined;
  };
  const mouse = (type, x, y, extra) =>
    send("Input.dispatchMouseEvent", {
      type,
      x: Math.round(x),
      y: Math.round(y),
      button: "left",
      clickCount: 1,
      ...(extra || {}),
    });

  await send("Page.enable");
  await send("Runtime.enable");
  /* A fixed viewport keeps the clamp of the card out of the comparison. */
  await send("Emulation.setDeviceMetricsOverride", {
    width: 1600,
    height: 1000,
    deviceScaleFactor: 1,
    mobile: false,
  });

  await send("Page.navigate", { url: `${baseUrl}/?command=xvg_show` });
  await sleep(2500);
  await evaluate(`(function () {
    var input = document.querySelector('#pathRows input');
    input.value = ${JSON.stringify(xvgPath)};
    input.dispatchEvent(new Event('input', { bubbles: true }));
    return true;
  })()`);
  await sleep(2500);
  const before = await evaluate(READ_STATE);

  await evaluate(`(function () {
    var engine = document.getElementById('engineSelect');
    engine.value = 'plotly';
    engine.dispatchEvent(new Event('change', { bubbles: true }));
    document.getElementById('renderBtn').click();
    return true;
  })()`);
  for (let attempt = 0; attempt < 120; attempt += 1) {
    await sleep(400);
    const ready = await evaluate(`(function () {
      var button = document.getElementById('renderBtn');
      var frame = document.getElementById('chartFrame');
      return !!button && !button.disabled && !!frame && !frame.hidden;
    })()`);
    if (ready && attempt > 3) {
      break;
    }
  }
  await sleep(800);
  const plotted = await evaluate(READ_STATE);

  const drag = plotted.point;
  await mouse("mousePressed", drag.x, drag.y, { buttons: 1 });
  await mouse("mouseMoved", drag.x, drag.y + 40, { buttons: 1 });
  await mouse("mouseMoved", drag.x, drag.y + 140, { buttons: 1 });
  await mouse("mouseReleased", drag.x, drag.y + 140, { buttons: 0 });
  await sleep(600);
  const stretched = await evaluate(READ_STATE);

  const reset = stretched.point;
  await mouse("mousePressed", reset.x, reset.y, { buttons: 1, clickCount: 1 });
  await mouse("mouseReleased", reset.x, reset.y, { buttons: 0, clickCount: 1 });
  await mouse("mousePressed", reset.x, reset.y, { buttons: 1, clickCount: 2 });
  await mouse("mouseReleased", reset.x, reset.y, { buttons: 0, clickCount: 2 });
  await sleep(600);
  const restored = await evaluate(READ_STATE);

  socket.close();
  chrome.kill();
  console.log(JSON.stringify({ before, plotted, stretched, restored }));
}

main().catch((error) => {
  console.error(error && error.message ? error.message : String(error));
  process.exit(1);
});
