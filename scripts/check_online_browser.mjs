#!/usr/bin/env node
/** Read-only actual Chrome acceptance. Running this file opens a new isolated browser.
 * All non-GET/HEAD requests are blocked. Never fills composers or clicks recovery controls.
 * Credentials are read from a restricted JSON file and are never recorded.
 */
import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import {parseArgs} from 'node:util';
import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import http from 'node:http';
import net from 'node:net';

const {values: args} = parseArgs({options: {
  base: {type: 'string', default: 'https://ai-dev.xcjk.com:8090'},
  'auth-file': {type: 'string', default: '.secrets/online-edge-auth.json'},
  'customer-id': {type: 'string'},
  'acceptance-result': {type: 'string'},
  output: {type: 'string'},
  'browser-channel': {type: 'string', default: 'chrome'},
  'timeout-seconds': {type: 'string', default: '90'},
  'offline-seconds': {type: 'string', default: '12'},
  headed: {type: 'boolean', default: false},
}});

class CheckFailure extends Error {}
function check(condition, message) { if (!condition) throw new CheckFailure(message); }
const now = () => new Date().toISOString();
const wait = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
const normalized = text => (text || '').replace(/\s+/g, ' ').trim();
const report = {started_at: now(), passed: false, checks: {}, network: [], console: [], pageerrors: [],
  blocked_writes: [], blocked_external_reads: [], events: [], snapshots: [],
  scope: 'actual isolated Chrome context; page navigation, GET reads, refresh, offline/online and tab takeover only',
  not_verified: ['本脚本不创建客户或发送消息', '没有并行真实消息时，无法验证正在增长的单回复气泡',
    '业务 API 写入、保存及发送幂等由单独 API 验收提供', '浏览器以外的服务器重启、资源容量和保留资源状态']};

let browser, context, output, networkProxy, offline = false;
let redactions = [];
const sessions = new Map();
const connections = [];
let pageCounter = 0;
let expected;

function safe(value) {
  if (Array.isArray(value)) return value.map(safe);
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([key, item]) =>
    [key, /password|authorization|token|secret|api_key/i.test(key) ? '[REDACTED]' : safe(item)]));
  if (typeof value === 'string') for (const secret of [...redactions].sort((a,b) => b.length-a.length)) {
    if (secret) value = value.split(secret).join('[REDACTED]');
  }
  return value;
}

async function save(name, value) {
  await fs.writeFile(path.join(output, name), JSON.stringify(safe(value), null, 2) + '\n', {mode: 0o600, flag: 'wx'});
}

const activeSse = () => connections.filter(row => row.active && row.status === 200 && !row.document_retired_at);

async function startNetworkProxy() {
  // TLS stays end-to-end between Chrome and ai-dev.xcjk.com. No keys, headers or bodies are inspected.
  const target = 'ai-dev.xcjk.com:8090', tunnels = new Map(), events = [];
  let blocked = false, sequence = 0;
  const server = http.createServer((request, response) => {response.writeHead(403); response.end();});
  server.on('connect', (request, client, head) => {
    client.on('error', () => {});
    if (request.url !== target || blocked) {
      events.push({at: now(), event: 'connect_rejected', reason: blocked ? 'offline_window' : 'target_not_allowed'});
      client.end('HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\n\r\n');
      return;
    }
    const id = ++sequence;
    const upstream = net.createConnection({host: 'ai-dev.xcjk.com', port: 8090});
    const row = {id, client, upstream};
    tunnels.set(id, row);
    const discard = () => {
      if (!tunnels.has(id)) return;
      tunnels.delete(id); client.destroy(); upstream.destroy();
      events.push({at: now(), event: 'tunnel_closed', id});
    };
    client.on('close', discard); upstream.on('close', discard);
    upstream.on('error', error => {events.push({at: now(), event: 'upstream_connect_error', id, code: error.code}); discard();});
    upstream.on('connect', () => {
      if (blocked || client.destroyed) {discard(); return;}
      client.write('HTTP/1.1 200 Connection Established\r\n\r\n');
      if (head.length) upstream.write(head);
      client.pipe(upstream); upstream.pipe(client);
      events.push({at: now(), event: 'tunnel_opened', id});
    });
  });
  await new Promise((resolve, reject) => {server.once('error', reject); server.listen(0, '127.0.0.1', resolve);});
  const address = server.address();
  const pause = () => {
    blocked = true;
    const ids = [...tunnels.keys()];
    events.push({at: now(), event: 'offline_begin', destroyed_tunnel_ids: ids});
    for (const row of tunnels.values()) {row.client.destroy(); row.upstream.destroy();}
    tunnels.clear();
    return {at: now(), destroyed_tunnel_ids: ids, destroyed_tunnels: ids.length};
  };
  return {url: `http://127.0.0.1:${address.port}`, pause,
    resume() {blocked = false; events.push({at: now(), event: 'offline_end'});},
    snapshot() {return {allowed_target: target, tls_interception: false, listen_host: '127.0.0.1',
      port: address.port, blocked, active_tunnels: tunnels.size, events};},
    async close() {pause(); await new Promise(resolve => server.close(resolve));},
  };
}

async function until(condition, message, seconds = Number(args['timeout-seconds'])) {
  const deadline = Date.now() + seconds * 1000;
  while (Date.now() < deadline) {
    if (await condition()) return;
    await wait(200);
  }
  throw new CheckFailure(message);
}

async function watch(page) {
  const id = `tab-${++pageCounter}`;
  const cdp = await context.newCDPSession(page);
  const state = {id, page, cdp, requests: new Map(), currentLoaderId: null};
  sessions.set(page, state);
  await cdp.send('Network.enable');
  await cdp.send('Page.enable');
  cdp.on('Page.frameNavigated', event => {
    if (event.frame.parentId) return;
    state.currentLoaderId = event.frame.loaderId;
    // Chrome may omit loadingFailed/Finished for an SSE whose document was destroyed.
    // Keep its raw network record, but never count it as a source in the new document.
    for (const row of state.requests.values()) if (row.loader_id && row.loader_id !== state.currentLoaderId && row.active) {
      row.document_retired_at = now();
      row.replaced_by_loader_id = state.currentLoaderId;
    }
  });
  cdp.on('Network.requestWillBeSent', event => {
    const url = new URL(event.request.url);
    const row = {tab: id, request_id: event.requestId, at: now(), path: url.pathname + url.search,
      method: event.request.method, type: event.type, loader_id: event.loaderId,
      frame_id: event.frameId, active: true, offline};
    state.requests.set(event.requestId, row);
    if (event.type === 'EventSource' || url.pathname === '/api/activity/events') connections.push(row);
  });
  cdp.on('Network.responseReceived', event => {
    const row = state.requests.get(event.requestId);
    if (!row) return;
    row.status = event.response.status;
    row.response_at = now();
    row.content_type = event.response.mimeType;
    // Header values, including authentication material, are never retained.
    if (row.type !== 'EventSource' && row.path !== '/api/activity/events') report.network.push({...row});
  });
  cdp.on('Network.loadingFinished', event => {
    const row = state.requests.get(event.requestId);
    if (row) {row.active = false; row.finished_at = now();}
  });
  cdp.on('Network.dataReceived', event => {
    const row = state.requests.get(event.requestId);
    if (!row || row.type !== 'EventSource') return;
    row.bytes_received = (row.bytes_received || 0) + event.dataLength;
    row.last_data_received_at = now();
  });
  cdp.on('Network.loadingFailed', event => {
    const row = state.requests.get(event.requestId);
    if (!row) return;
    Object.assign(row, {active: false, failed_at: now(), error: event.errorText, cancelled: !!event.canceled,
      failure_during_offline: offline});
    report.network.push({...row});
  });
  cdp.on('Network.eventSourceMessageReceived', event => {
    const record = {tab: id, at: now(), event: event.eventName, bytes: Buffer.byteLength(event.data || '')};
    try {
      const data = JSON.parse(event.data);
      if (String(data.customer_id) === args['customer-id']) Object.assign(record, {
        selected_customer: true, request_id: data.request_id, kind: data.kind, event: data.event || event.eventName,
        stream_revision: data.stream_revision, state: data.state, text_characters: (data.full_text || data.text || '').length});
    } catch {}
    report.events.push(record);
  });
  page.on('console', message => report.console.push({tab: id, at: now(), type: message.type(), text: message.text(), offline}));
  page.on('pageerror', error => report.pageerrors.push({tab: id, at: now(), message: error.message, offline}));
  page.on('close', () => {
    for (const row of state.requests.values()) if (row.active) {row.active = false; row.closed_with_tab = true;}
  });
  return state;
}

async function screenshot(page, filename) {
  const file = path.join(output, filename);
  await page.screenshot({path: file, fullPage: true});
  await fs.chmod(file, 0o600);
}

async function snapshot(page, name) {
  const value = await page.evaluate(() => {
    const log = document.querySelector('[role="log"][aria-label="客户视角消息"]');
    return {
      title: document.title, url: location.href,
      body_text: (document.body?.innerText || '').slice(0, 30000),
      headings: [...document.querySelectorAll('h1,h2,h3,h4,h5')].map(node => node.textContent),
      log: log ? {customer_id: log.dataset.customerId, conversation_id: log.dataset.conversationId,
        request_id: log.dataset.salesRequestId, phase: log.dataset.salesPhase,
        business_synced: log.dataset.salesBusinessSynced,
        messages: [...log.querySelectorAll('[data-message-id]')].map(node => ({
          message_id: node.dataset.messageId, seq: node.dataset.messageSeq, role: node.dataset.messageRole,
          text: node.querySelector('.message-bubble')?.textContent || ''})),
        streaming_bubbles: log.querySelectorAll('[data-streaming-delivery="true"]').length,
      } : null,
      alerts: [...document.querySelectorAll('[role="alert"],.ant-message-notice-content')].map(node => node.textContent),
      local_storage_keys: Object.keys(localStorage), session_storage_keys: Object.keys(sessionStorage),
    };
  });
  value.name = name;
  value.at = now();
  report.snapshots.push(value);
  await save(`${name}-dom.json`, value);
  return value;
}

async function readyCustomer(page) {
  const log = page.getByRole('log', {name: '客户视角消息', exact: true});
  await log.waitFor({state: 'visible'});
  await page.waitForFunction(customer => {
    const node = document.querySelector('[role="log"][aria-label="客户视角消息"]');
    return node?.dataset.customerId === customer && node.dataset.conversationId && node.querySelector('[data-message-id]');
  }, args['customer-id'], {timeout: Number(args['timeout-seconds']) * 1000});
  if (expected) await log.locator(`[data-message-id="${CSSescaped(expected.message_id)}"]`).waitFor({state: 'visible'});
  return log;
}

function CSSescaped(value) {
  check(/^[A-Za-z0-9_-]+$/.test(String(value)), 'message_id 不适合安全 DOM 定位');
  return String(value);
}

function assertSnapshot(value, baseline) {
  check(value.log?.customer_id === args['customer-id'], `${value.name} 客户身份不匹配`);
  const rows = value.log.messages;
  check(rows.length > 0 && new Set(rows.map(row => row.message_id)).size === rows.length, `${value.name} 消息为空或出现重复 message_id`);
  if (expected) {
    check(value.log.conversation_id === String(expected.conversation_id), `${value.name} conversation_id 与 API 验收不一致`);
    const found = rows.filter(row => row.message_id === String(expected.message_id));
    check(found.length === 1 && found[0].seq === String(expected.seq), `${value.name} 正式回复 message_id/seq 不匹配`);
    check(normalized(found[0].text) === normalized(expected.text), `${value.name} 正式回复正文与 API 验收不一致`);
  }
  if (baseline) {
    check(value.log.conversation_id === baseline.log.conversation_id, `${value.name} 刷新或恢复后会话身份变化`);
    check(rows.at(-1)?.message_id === baseline.log.messages.at(-1)?.message_id, `${value.name} 尾消息身份变化；请核对是否有并行写入`);
  }
}

async function locks(page) {
  return page.evaluate(async () => {
    if (!navigator.locks?.query || typeof BroadcastChannel === 'undefined') return {supported: false};
    const result = await navigator.locks.query();
    return {supported: true, held: result.held.filter(row => row.name === 'sales-activity-sse-v1'),
      pending: result.pending.filter(row => row.name === 'sales-activity-sse-v1')};
  });
}

async function sourceEvidence(page, name) {
  const sources = await page.evaluate(() => {
    const state = window.__salesSseProbeState;
    return state ? {document_id: state.document_id,
      instances: state.instances.map(row => ({id: row.id, ready_state: row.source.readyState}))} : null;
  });
  const {cdp} = sessions.get(page);
  const tree = await cdp.send('Page.getFrameTree');
  const result = {name, at: now(), tab: sessions.get(page).id,
    current_loader_id: tree.frameTree.frame.loaderId, sources, locks: await locks(page),
    current_document_sse: activeSse().filter(row => row.tab === sessions.get(page).id)
      .map(row => ({request_id: row.request_id, loader_id: row.loader_id, bytes_received: row.bytes_received || 0}))};
  (report.sse_evidence ||= []).push(result);
  return result;
}

async function main() {
  check(args.output && args['customer-id'], '--output 和 --customer-id 必填');
  check(Number(args['timeout-seconds']) >= 1 && Number(args['timeout-seconds']) <= 120, 'timeout-seconds 必须为 1 至 120');
  check(Number(args['offline-seconds']) >= 3 && Number(args['offline-seconds']) <= 30, 'offline-seconds 必须为 3 至 30');
  const base = new URL(args.base);
  check(base.protocol === 'https:' && base.port === '8090' && !base.username && !base.password
    && base.pathname === '/' && !base.search && !base.hash && base.hostname === 'ai-dev.xcjk.com',
    '--base 必须为 https://ai-dev.xcjk.com:8090，任务内 CONNECT 代理只允许该目标');
  check(/^[A-Za-z0-9_-]+$/.test(args['customer-id']), 'customer-id 格式无效');
  const authPath = path.resolve(args['auth-file']);
  const authStat = await fs.lstat(authPath);
  check(authStat.isFile() && !authStat.isSymbolicLink() && (authStat.mode & 0o077) === 0, '认证文件必须为权限 0600 或更严格的普通文件');
  const auth = JSON.parse(await fs.readFile(authPath, 'utf8'));
  check(typeof auth.username === 'string' && auth.username && typeof auth.password === 'string' && auth.password, '认证文件缺少 username/password');
  redactions = [auth.username, auth.password, 'Basic ' + Buffer.from(`${auth.username}:${auth.password}`).toString('base64')];
  const requestedOutput = path.resolve(args.output);
  await fs.mkdir(requestedOutput, {recursive: false, mode: 0o700});
  output = requestedOutput;
  report.base = base.origin;
  report.customer_id = args['customer-id'];
  report.browser_channel = args['browser-channel'];
  if (args['acceptance-result']) {
    const api = JSON.parse(await fs.readFile(args['acceptance-result'], 'utf8'));
    const row = api.customer_id ? api : api.cases?.find(item => String(item.customer_id) === args['customer-id']);
    check(row && String(row.customer_id) === args['customer-id'] && row.passed === true, '未找到指定客户的成功 API 验收结果');
    const turn = row.turns?.at(-1);
    check(turn?.sent?.message_id && turn.reply_text, 'API 结果缺少尾轮正式回执或正文');
    expected = {...turn.sent, conversation_id: row.conversation_id, text: turn.reply_text};
    report.expected_formal_message = {...expected, text_sha256: crypto.createHash('sha256').update(expected.text).digest('hex')};
  } else report.not_verified.push('未提供 --acceptance-result，不比较 API 正式回执和正文');
  const launch = {headless: !args.headed};
  if (args['browser-channel'] !== 'chromium') launch.channel = args['browser-channel'];
  networkProxy = await startNetworkProxy();
  browser = await chromium.launch(launch);
  report.browser_version = browser.version();
  context = await browser.newContext({httpCredentials: {username: auth.username, password: auth.password, origin: base.origin},
    proxy: {server: networkProxy.url}, ignoreHTTPSErrors: false,
    viewport: {width: 1440, height: 1000}, locale: 'zh-CN', serviceWorkers: 'block'});
  await context.addInitScript(() => {
    const Native = window.EventSource;
    const state = {document_id: crypto.randomUUID(), instances: []};
    window.__salesSseProbeState = state;
    window.EventSource = new Proxy(Native, {construct(Target, parameters) {
      const source = Reflect.construct(Target, parameters);
      state.instances.push({id: state.instances.length+1, source});
      return source;
    }});
  });
  await context.route('**/*', async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (!['GET', 'HEAD'].includes(request.method())) {
      report.blocked_writes.push({at: now(), method: request.method(), path: url.pathname});
      return route.abort('blockedbyclient');
    }
    if (url.origin !== base.origin && !['data:', 'blob:'].includes(url.protocol)) {
      report.blocked_external_reads.push({at: now(), origin: url.origin, path: url.pathname});
      return route.abort('blockedbyclient');
    }
    return route.continue();
  });
  const page = await context.newPage();
  await watch(page);
  page.setDefaultTimeout(Number(args['timeout-seconds']) * 1000);
  report.current_check = '首页 DOM 与截图';
  await page.goto(base.origin + '/', {waitUntil: 'domcontentloaded'});
  await page.getByRole('heading', {name: 'AI销冠', exact: true}).waitFor({state: 'visible'});
  await wait(1500);
  await snapshot(page, '01-home');
  await screenshot(page, '01-home.png');
  report.checks.home_loaded = true;

  const target = `${base.origin}/#/chat?customer_id=${encodeURIComponent(args['customer-id'])}`;
  report.current_check = '隔离客户身份、正式气泡与 SSE';
  await page.goto(target, {waitUntil: 'domcontentloaded'});
  await readyCustomer(page);
  await until(() => activeSse().length === 1, '客户页未建立唯一成功 SSE 连接');
  const initialSources = await sourceEvidence(page, 'initial_customer');
  check(initialSources.sources?.instances.filter(row => row.ready_state === 1).length === 1,
    '客户页实际 EventSource OPEN 数量不是 1');
  const baseline = await snapshot(page, '02-customer');
  assertSnapshot(baseline);
  await screenshot(page, '02-customer.png');
  report.checks.customer_identity_and_unique_bubbles = true;
  report.checks.browser_sse_connected = true;

  report.current_check = '刷新保持原客户、会话和正式消息';
  await page.reload({waitUntil: 'domcontentloaded'});
  await readyCustomer(page);
  await until(() => activeSse().length === 1, '刷新后 SSE 未恢复唯一连接');
  const refreshSources = await sourceEvidence(page, 'after_reload');
  check(refreshSources.sources?.instances.filter(row => row.ready_state === 1).length === 1
    && refreshSources.locks.held?.length === 1 && refreshSources.locks.pending?.length === 0,
    '刷新后实际 EventSource/WebLock 未恢复唯一持有');
  const refreshed = await snapshot(page, '03-refreshed');
  assertSnapshot(refreshed, baseline);
  await screenshot(page, '03-refreshed.png');
  report.checks.refresh_identity_and_messages = true;

  report.current_check = '浏览器离线及在线恢复';
  const beforeOffline = connections.length;
  const sourcesBeforeCut = activeSse().map(row => row.request_id);
  offline = true;
  report.tcp_disruption = networkProxy.pause();
  check(report.tcp_disruption.destroyed_tunnels > 0, '任务代理没有已建立 tunnel，未证明真实 TCP 中断');
  await context.setOffline(true);
  const offlineHealth = await page.evaluate(async () => {
    try {await fetch('/api/health', {cache: 'no-store'}); return 'unexpected_success';}
    catch {return 'failed_as_expected';}
  });
  check(offlineHealth === 'failed_as_expected', '离线状态仍能读取网络 health，未证明离线切换');
  await wait(Number(args['offline-seconds']) * 1000);
  await until(() => !activeSse().some(row => sourcesBeforeCut.includes(row.request_id)),
    '真实 tunnel 关闭后，原 SSE 未报告中断，不能确认断线演练', 15);
  const offlineSources = await sourceEvidence(page, 'offline_tcp_tunnels_destroyed');
  check(offlineSources.sources?.instances.filter(row => row.ready_state === 1).length === 0,
    '真实 TCP 中断期间仍有 OPEN EventSource');
  const disconnected = await snapshot(page, '04-offline');
  assertSnapshot(disconnected, baseline);
  await screenshot(page, '04-offline.png');
  offline = false;
  networkProxy.resume();
  await context.setOffline(false);
  await until(async () => page.evaluate(async () => {
    try {return (await fetch('/api/health', {cache: 'no-store'})).status === 200;} catch {return false;}
  }), '恢复在线后 health 仍不可读', 30);
  await until(() => connections.slice(beforeOffline).some(row => row.active && row.status === 200),
    '离线恢复后未观察到新的成功 SSE 请求，无法证明自动重连', 40);
  await until(() => activeSse().length === 1, '离线恢复后 SSE 成功连接数量不是 1', 15);
  await sourceEvidence(page, 'after_network_reconnect');
  await readyCustomer(page);
  const recovered = await snapshot(page, '05-online');
  assertSnapshot(recovered, baseline);
  await screenshot(page, '05-online.png');
  report.checks.offline_online_http_and_sse_reconnection = true;

  report.current_check = '双标签共享 SSE';
  const second = await context.newPage();
  await watch(second);
  second.setDefaultTimeout(Number(args['timeout-seconds']) * 1000);
  await second.goto(target, {waitUntil: 'domcontentloaded'});
  await readyCustomer(second);
  await wait(1500);
  const lockState = await locks(second);
  report.shared_lock = lockState;
  const sharedOwner = await sourceEvidence(page, 'dual_first_tab');
  const sharedFollower = await sourceEvidence(second, 'dual_second_tab');
  check([sharedOwner, sharedFollower].reduce((sum, state) => sum +
    (state.sources?.instances.filter(row => row.ready_state === 1).length || 0), 0) === 1,
    '双标签真实 EventSource OPEN 总数不是 1');
  report.shared_connection_observation = {at: now(), active_sse: activeSse().map(row => ({tab: row.tab, request_id: row.request_id}))};
  check(lockState.supported && lockState.held.length === 1 && lockState.pending.length === 1,
    '双标签未形成一项持有、一项等待的 SSE WebLock');
  check(activeSse().length === 1, '双标签存在多于或少于 1 条成功 SSE 连接');
  assertSnapshot(await snapshot(second, '06-second-tab'), baseline);
  await screenshot(second, '06-second-tab.png');
  report.checks.cross_tab_single_connection = true;

  report.current_check = '关闭 SSE 所有者后的另一标签接管';
  const ownerConnection = activeSse()[0];
  const owner = [...sessions.values()].find(state => state.id === ownerConnection.tab);
  const survivor = owner.page === page ? second : page;
  const survivorId = sessions.get(survivor).id;
  const beforeClose = connections.length;
  await owner.page.close();
  await until(() => connections.slice(beforeClose).some(row => row.tab === survivorId && row.active && row.status === 200),
    '关闭所有者后另一标签未接管 SSE', 30);
  await until(() => activeSse().length === 1, '接管后没有保持唯一成功 SSE 连接', 15);
  await readyCustomer(survivor);
  assertSnapshot(await snapshot(survivor, '07-takeover'), baseline);
  await screenshot(survivor, '07-takeover.png');
  report.takeover_lock = await locks(survivor);
  const takeoverSources = await sourceEvidence(survivor, 'after_owner_close_takeover');
  check(takeoverSources.sources?.instances.filter(row => row.ready_state === 1).length === 1,
    '接管标签实际 EventSource OPEN 数量不是 1');
  report.takeover_observation = {at: now(), survivor: survivorId, active_sse: activeSse().map(row => ({tab: row.tab, request_id: row.request_id}))};
  report.checks.cross_tab_owner_close_takeover = true;
  check(report.blocked_writes.length === 0, '页面尝试了写请求；已在浏览器路由层拒绝，需核对触发来源');
  check(report.pageerrors.length === 0, '浏览器出现未处理 JavaScript 错误');
  const unexpectedNetwork = report.network.filter(row => row.status >= 500 && !row.failure_during_offline);
  check(unexpectedNetwork.length === 0, '只读浏览器检查出现服务端 5xx');
  report.passed = true;
  delete report.current_check;
}

try {
  await main();
} catch (error) {
  report.first_failure = {at: now(), check: report.current_check || '初始化', type: error.name,
    message: error instanceof CheckFailure ? error.message : '浏览器、网络或页面操作失败，详见受限证据；未自动重试'};
  if (context && output) {
    const page = context.pages().find(item => !item.isClosed());
    if (page) {
      try {await snapshot(page, 'failure'); await screenshot(page, 'failure.png');} catch {}
    }
  }
} finally {
  if (networkProxy) networkProxy.pause();
  if (context) {try {await context.setOffline(false);} catch {} try {await context.close();} catch {}}
  if (browser) {try {await browser.close();} catch {}}
  if (networkProxy) {try {await networkProxy.close();} catch {} report.network_proxy = networkProxy.snapshot();}
  report.sse_connections = connections;
  report.finished_at = now();
  if (output) {
    try {await save('result.json', report);} catch (error) {
      // Existing evidence is never overwritten.
      process.stderr.write('结果文件未写入；保留已有文件，请核对输出目录。\n');
      report.passed = false;
    }
  }
  process.stdout.write(JSON.stringify(safe({passed: report.passed, output: output || null, first_failure: report.first_failure})) + '\n');
  process.exitCode = report.passed ? 0 : 1;
}
