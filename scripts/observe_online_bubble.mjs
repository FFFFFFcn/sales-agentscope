#!/usr/bin/env node
/** Passive DOM observer; requires another authorized process to generate the live reply.
 * Does not send messages. Blocks every browser request except same-origin GET/HEAD.
 * Stores text lengths/hashes and screenshots; never stores raw reply text or credentials.
 */
import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import {parseArgs} from 'node:util';
import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';

const {values: args} = parseArgs({options: {
  base: {type: 'string', default: 'https://ai-dev.xcjk.com:8090'},
  'auth-file': {type: 'string', default: '.secrets/online-edge-auth.json'},
  'customer-id': {type: 'string'}, output: {type: 'string'},
  seconds: {type: 'string', default: '120'},
  'browser-channel': {type: 'string', default: 'chrome'},
}});
class CheckFailure extends Error {}
const check = (condition, message) => {if (!condition) throw new CheckFailure(message);};
const utc = () => new Date().toISOString();
const wait = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
const hash = text => crypto.createHash('sha256').update(text || '').digest('hex');
const report = {started_at: utc(), passed: false, status: 'initializing', sample_interval_ms: 200,
  continuous_growth_observed: false, single_bubble_formal_replacement_observed: false,
  blocked_writes: [], checks: {}, requests: [],
  not_verified: ['观察期间未出现满足增长及正式替换条件的真实请求时，不判为通过',
    '本脚本不创建客户、不发送消息、不调用恢复操作、不用展示动画代替模型或业务事实']};
let browser, context, output, log;
const requests = new Map();
let completed, finalStableSamples = 0, sampleIndex = 0;

async function readDOM(page) {
  return page.evaluate(customer => {
    const log = document.querySelector('[role="log"][aria-label="客户视角消息"]');
    if (!log || log.dataset.customerId !== customer) return {ready: false};
    const state = window.__salesReadonlyBubbleObserver ||= {ids: new WeakMap(), next: 0};
    const nodeId = node => {
      if (!state.ids.has(node)) state.ids.set(node, ++state.next);
      return state.ids.get(node);
    };
    const currentRequest = log.dataset.salesRequestId || null;
    const drafts = [...log.querySelectorAll('[data-reply-stream],[data-message-id^="preview-"]')].map(node => ({
      request_id: node.dataset.replyStream || currentRequest,
      preview_message_id: node.dataset.messageId || null,
      node_id: nodeId(node), text: node.querySelector('.message-bubble')?.textContent || '',
      kind: node.hasAttribute('data-reply-stream') ? 'reply_stream' : 'projected_preview',
    }));
    const formal = [...log.querySelectorAll('[data-message-id][data-message-role="ai"]')]
      .filter(node => !node.dataset.messageId.startsWith('preview-') && Number(node.dataset.messageSeq) > 0)
      .map(node => ({message_id: node.dataset.messageId, seq: Number(node.dataset.messageSeq), node_id: nodeId(node),
        text: node.querySelector('.message-bubble')?.textContent || ''}));
    return {ready: true, customer_id: log.dataset.customerId, conversation_id: log.dataset.conversationId,
      request_id: currentRequest, through_seq: Number(log.dataset.salesThroughSeq) || null,
      phase: log.dataset.salesPhase || null, business_synced: log.dataset.salesBusinessSynced === 'true',
      drafts, formal};
  }, args['customer-id']);
}

function metadata(value) {
  return {ready: value.ready, customer_id: value.customer_id, conversation_id: value.conversation_id,
    request_id: value.request_id, through_seq: value.through_seq, phase: value.phase,
    business_synced: value.business_synced,
    drafts: (value.drafts || []).map(row => ({request_id: row.request_id, node_id: row.node_id,
      preview_message_id: row.preview_message_id, kind: row.kind, characters: Array.from(row.text).length,
      text_sha256: hash(row.text)})),
    formal: (value.formal || []).map(row => ({message_id: row.message_id, seq: row.seq, node_id: row.node_id,
      characters: Array.from(row.text).length, text_sha256: hash(row.text)}))};
}

async function shot(page, filename) {
  const target = page.locator('section.chat-main');
  await target.screenshot({path: path.join(output, filename)});
  await fs.chmod(path.join(output, filename), 0o600);
}

function publicRequest(row) {
  return {request_id: row.request_id, conversation_id: row.conversation_id, through_seq: row.through_seq,
    first_seen_at: row.first_seen_at, last_seen_at: row.last_seen_at,
    growth_transitions: row.growth_transitions, prefix_monotonic: row.prefix_monotonic,
    max_draft_nodes: row.max_draft_nodes, observed_node_ids: [...row.node_ids],
    lengths: row.lengths, last_characters: Array.from(row.last_text).length,
    last_text_sha256: hash(row.last_text), formal_replacement: row.formal_replacement || null,
    stable_formal_samples: row.stable_formal_samples};
}

async function sample(page, value) {
  const at = utc();
  const meta = {...metadata(value), sampled_at: at, sample: ++sampleIndex};
  await log.write(JSON.stringify(meta) + '\n');
  if (!value.ready) return;
  for (const draft of value.drafts) {
    if (!draft.request_id) continue; // No request binding means no evidence for passing.
    let row = requests.get(draft.request_id);
    if (!row) {
      row = {request_id: draft.request_id, conversation_id: value.conversation_id,
        through_seq: value.request_id === draft.request_id ? value.through_seq : null,
        first_seen_at: at, last_seen_at: at, last_text: draft.text, lengths: [{at, characters: Array.from(draft.text).length}],
        growth_transitions: 0, prefix_monotonic: true, max_draft_nodes: 0, node_ids: new Set(),
        preview_ids: new Set(), stable_formal_samples: 0};
      requests.set(draft.request_id, row);
      await shot(page, `draft-${requests.size}-first.png`);
    }
    const matching = value.drafts.filter(item => item.request_id === draft.request_id);
    row.max_draft_nodes = Math.max(row.max_draft_nodes, matching.length);
    check(matching.length === 1, `同一 request_id 出现 ${matching.length} 个预览气泡`);
    row.node_ids.add(draft.node_id);
    if (draft.preview_message_id) row.preview_ids.add(draft.preview_message_id);
    if (!row.through_seq && value.request_id === draft.request_id && value.through_seq) row.through_seq = value.through_seq;
    if (row.last_text !== draft.text) {
      const monotonic = draft.text.length > row.last_text.length && draft.text.startsWith(row.last_text);
      row.prefix_monotonic &&= monotonic;
      check(monotonic, '同一请求预览正文发生截断或非前缀替换');
      row.growth_transitions++;
      row.last_text = draft.text;
      row.lengths.push({at, characters: Array.from(draft.text).length});
      if (row.growth_transitions === 3) await shot(page, `draft-${[...requests.keys()].indexOf(row.request_id)+1}-growth3.png`);
    }
    row.last_seen_at = at;
  }
  for (const row of requests.values()) {
    if (row.formal_replacement || !row.last_text || !row.through_seq) continue;
    if (value.request_id !== row.request_id || !value.business_synced || value.phase !== 'visible') continue;
    const expected = value.formal.filter(item => item.seq === row.through_seq + 1);
    if (expected.length !== 1 || expected[0].text !== row.last_text) continue;
    const sameDrafts = value.drafts.filter(item => item.request_id === row.request_id);
    const duplicates = value.formal.filter(item => item.seq > row.through_seq && item.text === row.last_text);
    check(sameDrafts.length === 0 && duplicates.length === 1, '正式消息替换后仍有重复预览或重复正文');
    row.formal_replacement = {at, message_id: expected[0].message_id, seq: expected[0].seq,
      node_id: expected[0].node_id, characters: Array.from(expected[0].text).length,
      text_sha256: hash(expected[0].text), duplicate_drafts: 0, duplicate_formal_texts: 0,
      business_synced: true};
    await shot(page, `draft-${[...requests.keys()].indexOf(row.request_id)+1}-formal.png`);
  }
  for (const row of requests.values()) {
    if (!row.formal_replacement || row.stable_formal_samples >= 3) continue;
    const saved = value.formal.filter(item => item.message_id === row.formal_replacement.message_id);
    const obsolete = value.drafts.filter(item => item.request_id === row.request_id
      || item.preview_message_id && row.preview_ids.has(item.preview_message_id));
    check(saved.length === 1 && saved[0].text === row.last_text && obsolete.length === 0,
      '正式替换后的稳定采样仍发现丢失或重复预览');
    row.stable_formal_samples++;
    if (row.growth_transitions >= 3 && row.prefix_monotonic && row.max_draft_nodes === 1) {
      completed = row;
      finalStableSamples = row.stable_formal_samples;
    }
  }
}

async function main() {
  check(args.output && /^[A-Za-z0-9_-]+$/.test(args['customer-id'] || ''), '需要 --customer-id 和全新 --output 目录');
  check(Number(args.seconds) >= 1 && Number(args.seconds) <= 600, 'seconds 必须为 1 至 600');
  const base = new URL(args.base);
  check(base.protocol === 'https:' && base.port === '8090' && !base.username && !base.password
    && base.pathname === '/' && !base.search && !base.hash, 'base 必须为无凭据的 HTTPS 8090 Origin');
  const authFile = path.resolve(args['auth-file']);
  const stat = await fs.lstat(authFile);
  check(stat.isFile() && !stat.isSymbolicLink() && (stat.mode & 0o077) === 0, '认证文件须为权限 0600 或更严格的普通文件');
  const auth = JSON.parse(await fs.readFile(authFile, 'utf8'));
  check(typeof auth.username === 'string' && auth.username && typeof auth.password === 'string' && auth.password, '认证文件缺少 username/password');
  const targetOutput = path.resolve(args.output);
  await fs.mkdir(targetOutput, {mode: 0o700});
  output = targetOutput;
  log = await fs.open(path.join(output, 'samples.jsonl'), 'wx', 0o600);
  report.customer_id = args['customer-id'];
  report.duration_limit_seconds = Number(args.seconds);
  const launch = {headless: true};
  if (args['browser-channel'] !== 'chromium') launch.channel = args['browser-channel'];
  browser = await chromium.launch(launch);
  report.browser_version = browser.version();
  context = await browser.newContext({httpCredentials: {username: auth.username, password: auth.password, origin: base.origin},
    ignoreHTTPSErrors: false, serviceWorkers: 'block', viewport: {width: 1440, height: 1000}, locale: 'zh-CN'});
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url());
    if (!['GET', 'HEAD'].includes(request.method())) {
      report.blocked_writes.push({at: utc(), method: request.method(), path: url.pathname});
      return route.abort('blockedbyclient');
    }
    if (url.origin !== base.origin && !['data:', 'blob:'].includes(url.protocol)) return route.abort('blockedbyclient');
    return route.continue();
  });
  const page = await context.newPage();
  page.setDefaultTimeout(30000);
  await page.goto(`${base.origin}/#/chat?customer_id=${encodeURIComponent(args['customer-id'])}`, {waitUntil: 'domcontentloaded'});
  await page.getByRole('log', {name: '客户视角消息', exact: true}).waitFor({state: 'visible'});
  report.status = 'observing';
  process.stdout.write(JSON.stringify({status: 'observing', customer_id: args['customer-id'], at: utc(), duration_seconds: Number(args.seconds)}) + '\n');
  const started = Date.now(), deadline = started + Number(args.seconds) * 1000;
  while (Date.now() < deadline && finalStableSamples < 3) {
    const tick = Date.now();
    await sample(page, await readDOM(page));
    await wait(Math.max(0, 200 - (Date.now()-tick)));
  }
  report.observed_seconds = (Date.now()-started)/1000;
  check(report.blocked_writes.length === 0, '页面尝试写请求；路由层已拒绝，需核对来源');
  report.requests = [...requests.values()].map(publicRequest);
  report.passed = !!completed && finalStableSamples >= 3;
  const replacements = [...requests.values()].filter(row => row.formal_replacement && row.stable_formal_samples >= 3);
  report.continuous_growth_observed = [...requests.values()].some(row => row.growth_transitions >= 3 && row.prefix_monotonic);
  report.single_bubble_formal_replacement_observed = replacements.length > 0;
  report.status = report.passed ? 'passed' : replacements.length ? 'replacement_observed_growth_not_proven' : 'insufficient_observation';
  report.checks = {same_request_at_least_three_prefix_growth_transitions: report.continuous_growth_observed,
    one_draft_node_per_request: requests.size > 0 && [...requests.values()].every(row => row.max_draft_nodes === 1),
    formal_id_seq_replacement_without_duplicate: replacements.length > 0,
    stable_formal_samples: replacements.map(row => ({request_id: row.request_id, samples: row.stable_formal_samples}))};
  if (!report.passed) report.reason = '真实观察未同时满足三次前缀增长、同请求唯一预览、business_synced 正式替换及三次稳定采样；不能判为通过';
  await shot(page, 'final.png');
}

try {await main();}
catch (error) {
  report.status = 'failed';
  report.first_failure = {at: utc(), type: error.name,
    message: error instanceof CheckFailure ? error.message : '浏览器或读取操作失败；未重试、未发送消息'};
  report.requests = [...requests.values()].map(publicRequest);
  if (context && output) {const page = context.pages()[0]; if (page) try {await shot(page, 'failure.png');} catch {}}
} finally {
  if (context) try {await context.close();} catch {}
  if (browser) try {await browser.close();} catch {}
  if (log) await log.close();
  report.finished_at = utc();
  if (output) await fs.writeFile(path.join(output, 'result.json'), JSON.stringify(report, null, 2) + '\n', {mode: 0o600, flag: 'wx'});
  process.stdout.write(JSON.stringify({passed: report.passed, status: report.status, output: output || null,
    observed_requests: report.requests.length, first_failure: report.first_failure}) + '\n');
  process.exitCode = report.passed ? 0 : 1;
}
