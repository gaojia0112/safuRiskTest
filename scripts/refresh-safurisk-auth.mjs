import { readFile, writeFile } from 'node:fs/promises';
import { createInterface } from 'node:readline/promises';
import { stdin as input, stdout as output } from 'node:process';
import { createHmac, randomUUID } from 'node:crypto';

const AUTH_TOKEN_KEY = 'AUTH_AhF5PuH9Z';
const AUTH_USER_KEY = 'USER_N6W6EDBZ';
const REFRESH_TOKEN_KEY = 'refresh_token';
const FINGERPRINT_KEY = 'YnJvd3Nlcl9maW5nZXJwcmludA==';

const args = parseArgs(process.argv.slice(2));
if (args.help) {
  printHelp();
  process.exit(0);
}

const envPath = args.env || '.env';
const env = parseEnv(await readTextIfExists(envPath));
const profile = String(args.profile || 'prod').toLowerCase();
if (!['prod', 'test'].includes(profile)) {
  throw new Error(`Unsupported Safurisk profile: ${profile}. Expected prod or test.`);
}
const isTest = profile === 'test';
const storagePath = args.storage || (isTest ? '.auth/storage.json' : '.auth/safurisk-prod.json');
const baseUrl = isTest
  ? resolveEnv(env.SAFURISK_TEST_BASE_URL, env) || 'https://mercury-test.mohicanstech.com'
  : resolveEnv(env.SAFURISK_PROD_BASE_URL, env) || 'https://safurisk.com';
const email = isTest
  ? resolveEnv(env.SAFURISK_TEST_USER, env) || resolveEnv(env.SAFURISK_USER, env)
  : resolveEnv(env.SAFURISK_PROD_USER, env) || resolveEnv(env.SAFURISK_USER, env);
const password = isTest
  ? resolveEnv(env.SAFURISK_TEST_PASSWORD, env) || resolveEnv(env.SAFURISK_PASSWORD, env)
  : resolveEnv(env.SAFURISK_PROD_PASSWORD, env) || resolveEnv(env.SAFURISK_PASSWORD, env);
const totpSecret = isTest
  ? resolveEnv(env.SAFURISK_TEST_TOTP_SECRET, env) || resolveEnv(env.SAFURISK_TOTP_SECRET, env)
  : resolveEnv(env.SAFURISK_PROD_TOTP_SECRET, env) || resolveEnv(env.SAFURISK_TOTP_SECRET, env);
const configuredMfaCode =
  args.code ||
  process.env.SAFURISK_MFA_CODE ||
  resolveEnv(isTest ? env.SAFURISK_TEST_TOTP_CODE : env.SAFURISK_PROD_TOTP_CODE, env) ||
  resolveEnv(env.SAFURISK_TOTP_CODE, env);

if (!email || !password) {
  throw new Error(`Missing Safurisk ${profile} username or password in .env`);
}

const storageState = JSON.parse(await readTextIfExists(storagePath, '{"cookies":[],"origins":[]}'));
const localStorage = localStorageForOrigin(storageState, baseUrl);
const fingerprint = localStorage.get(FINGERPRINT_KEY) || randomUUID().replaceAll('-', '');

const loginResponse = await postJson(baseUrl, '/api/auth/login', {
  email: String(email).replace(/\s/g, ''),
  password: String(password).replace(/\s/g, ''),
}, fingerprint);

if (loginResponse.code !== 200) {
  throw new Error(`Safurisk login failed: code=${loginResponse.code} message=${loginResponse.message || 'unknown'}`);
}

let authData = loginResponse.data;
if (authData?.mfaRequired && authData?.mfaTicket) {
  const code = await resolveMfaCode(configuredMfaCode, totpSecret);
  const verifyResponse = await postJson(baseUrl, '/api/auth/mfa/verify', {
    mfaTicket: authData.mfaTicket,
    method: 'totp',
    code: String(code).trim(),
  }, fingerprint);

  if (verifyResponse.code !== 200) {
    throw new Error(`Safurisk MFA failed: code=${verifyResponse.code} message=${verifyResponse.message || 'unknown'}`);
  }
  authData = verifyResponse.data;
}

if (!authData?.token || !authData?.refreshToken) {
  throw new Error('Safurisk login succeeded but did not return token/refreshToken');
}

localStorage.set(AUTH_TOKEN_KEY, authData.token);
localStorage.set(REFRESH_TOKEN_KEY, authData.refreshToken);
localStorage.set(AUTH_USER_KEY, JSON.stringify(authData.user || {}));
localStorage.set(FINGERPRINT_KEY, fingerprint);
localStorage.set('sessionLastActivity', String(Date.now()));
writeLocalStorageForOrigin(storageState, baseUrl, localStorage);
await writeFile(storagePath, `${JSON.stringify(storageState, null, 2)}\n`, 'utf8');

console.log(`Safurisk auth refreshed: ${storagePath}`);

function parseArgs(argv) {
  const parsed = {};
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];
    if (arg === '--help' || arg === '-h') parsed.help = true;
    else if (arg === '--code') parsed.code = argv[++index];
    else if (arg.startsWith('--code=')) parsed.code = arg.slice('--code='.length);
    else if (arg === '--env') parsed.env = argv[++index];
    else if (arg.startsWith('--env=')) parsed.env = arg.slice('--env='.length);
    else if (arg === '--profile') parsed.profile = argv[++index];
    else if (arg.startsWith('--profile=')) parsed.profile = arg.slice('--profile='.length);
    else if (arg === '--storage') parsed.storage = argv[++index];
    else if (arg.startsWith('--storage=')) parsed.storage = arg.slice('--storage='.length);
  }
  return parsed;
}

function printHelp() {
  console.log([
    'Usage: node scripts/refresh-safurisk-auth.mjs [--profile prod|test] [--code 123456]',
    '',
    'Reads Safurisk credentials from .env, verifies MFA when required,',
    'and writes fresh auth tokens to the profile-specific storage state.',
  ].join('\n'));
}

async function readTextIfExists(path, fallback = '') {
  try {
    return await readFile(path, 'utf8');
  } catch (error) {
    if (error?.code === 'ENOENT') return fallback;
    throw error;
  }
}

function parseEnv(content) {
  const values = {};
  for (const rawLine of content.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith('#') || !line.includes('=')) continue;
    const separator = line.indexOf('=');
    const key = line.slice(0, separator).trim();
    let value = line.slice(separator + 1).trim();
    if (
      (value.startsWith('"') && value.endsWith('"')) ||
      (value.startsWith("'") && value.endsWith("'"))
    ) {
      value = value.slice(1, -1);
    }
    values[key] = value;
  }
  return values;
}

function resolveEnv(value, env) {
  if (!value) return value;
  const match = value.match(/^\$\{([^}]+)\}$/);
  return match ? env[match[1]] : value;
}

function originFromUrl(url) {
  const parsed = new URL(url);
  return `${parsed.protocol}//${parsed.host}`;
}

function localStorageForOrigin(storageState, baseUrl) {
  const origin = originFromUrl(baseUrl);
  const originState = (storageState.origins || []).find((item) => item.origin === origin);
  return new Map((originState?.localStorage || []).map((item) => [item.name, item.value]));
}

function writeLocalStorageForOrigin(storageState, baseUrl, localStorage) {
  const origin = originFromUrl(baseUrl);
  storageState.origins ||= [];
  let originState = storageState.origins.find((item) => item.origin === origin);
  if (!originState) {
    originState = { origin, localStorage: [] };
    storageState.origins.push(originState);
  }
  originState.localStorage = Array.from(localStorage.entries()).map(([name, value]) => ({
    name,
    value: String(value),
  }));
}

async function promptMfaCode() {
  const rl = createInterface({ input, output });
  try {
    return await rl.question('Safurisk MFA code: ');
  } finally {
    rl.close();
  }
}

async function resolveMfaCode(configuredCode, secret) {
  if (configuredCode) return String(configuredCode).trim();
  if (secret) return generateTotp(secret);
  if (!input.isTTY) {
    throw new Error(
      'Safurisk MFA is required. Pass --code 123456 or set SAFURISK_PROD_TOTP_SECRET/SAFURISK_PROD_TOTP_CODE.',
    );
  }
  return promptMfaCode();
}

async function postJson(baseUrl, path, payload, fingerprint) {
  const response = await fetch(`${baseUrl.replace(/\/+$/, '')}${path}`, {
    method: 'POST',
    headers: {
      accept: 'application/json, text/plain, */*',
      'content-type': 'application/json',
      origin: baseUrl,
      referer: `${baseUrl.replace(/\/+$/, '')}/login`,
      'x-device-fingerprint': fingerprint,
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(`HTTP ${response.status} ${response.statusText}`);
  }
  return response.json();
}

function generateTotp(secret, now = Date.now(), stepSeconds = 30, digits = 6) {
  const key = decodeBase32(String(secret).replace(/\s+/g, ''));
  const counter = Math.floor(now / 1000 / stepSeconds);
  const counterBuffer = Buffer.alloc(8);
  counterBuffer.writeUInt32BE(Math.floor(counter / 0x100000000), 0);
  counterBuffer.writeUInt32BE(counter >>> 0, 4);

  const digest = createHmac('sha1', key).update(counterBuffer).digest();
  const offset = digest[digest.length - 1] & 0x0f;
  const binary =
    ((digest[offset] & 0x7f) << 24) |
    ((digest[offset + 1] & 0xff) << 16) |
    ((digest[offset + 2] & 0xff) << 8) |
    (digest[offset + 3] & 0xff);
  return String(binary % 10 ** digits).padStart(digits, '0');
}

function decodeBase32(secret) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  const normalized = secret.toUpperCase().replace(/=+$/g, '');
  let bits = '';
  for (const char of normalized) {
    const value = alphabet.indexOf(char);
    if (value === -1) {
      throw new Error('Invalid TOTP secret: expected base32 characters');
    }
    bits += value.toString(2).padStart(5, '0');
  }

  const bytes = [];
  for (let index = 0; index + 8 <= bits.length; index += 8) {
    bytes.push(parseInt(bits.slice(index, index + 8), 2));
  }
  return Buffer.from(bytes);
}
