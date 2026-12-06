import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  scenarios: {
    performance_evaluator: {
      executor: 'ramping-vus',
      startVUs: 5,
      stages: [
        { duration: '5s', target: 5 },
      ],
      gracefulRampDown: '0s',
      gracefulStop: '0s',
    },
  },
  thresholds: {
    'http_req_duration{endpoint:endpoint_0}': ['p(95)>=0'],
    'http_reqs{endpoint:endpoint_0}': ['count>=0'],
    'http_req_failed{endpoint:endpoint_0}': ['rate>=0'],
  }
};

const BASE_URL = "http://127.0.0.1:8080";

// Target authentication (additive; see module docstring). Only the two
// FIXED, NON-SECRET env-var NAMES appear in this source -- the real value,
// if any, exists solely as a k6-subprocess environment variable set by
// app/services/k6_engine/engine.py via app/services/auth_headers.py::
// build_auth_env(), never written here. Absent/unset -> AUTH_HEADERS is
// {}, identical to this script's pre-existing no-auth behavior.
const AUTH_HEADER_NAME = __ENV.PERF_EVAL_AUTH_HEADER_NAME || '';
const AUTH_HEADER_VALUE = __ENV.PERF_EVAL_AUTH_HEADER_VALUE || '';
const AUTH_HEADERS = AUTH_HEADER_NAME ? { [AUTH_HEADER_NAME]: AUTH_HEADER_VALUE } : {};

// HTTP status-code evidence (additive; see module docstring's "HTTP
// status-code evidence" section). A dynamically-named, always-true check
// per distinct observed status -- k6's --summary-export includes
// root_group.checks unconditionally (no threshold trick needed, unlike
// the per-endpoint tagged submetrics below), so this is the smallest
// mechanism that reports EXACTLY the statuses this run actually observed,
// never a hardcoded/guessed list. Can never fail or affect k6's exit code.
function recordHttpStatus(res) {
  check(res, { ['http_status_' + res.status]: () => true });
}


// --- Redirect safety (see module docstring) ---------------------------------
// k6 follows HTTP redirects by default; this script NEVER does. Every request
// is issued through requestWithRedirectPolicy(), which pins `redirects: 0`
// and re-validates each 3xx hop against the same target-safety policy the
// application applies before execution (target_url_safety.py / probe.ts):
//   http/https only, no embedded credentials, cloud-metadata/link-local
//   destinations always blocked, private/loopback destinations blocked iff
//   ALLOW_PRIVATE is false (TARGET_SSRF_POLICY=block_private), at most
//   MAX_REDIRECTS (3) hops -- and a host that is neither the authorized
//   target host nor a statically validatable IP literal is REFUSED
//   (k6 has no DNS API -- fail closed, never follow an unvalidated hop).
// A refused/over-limit redirect is returned UNFOLLOWED: the 3xx itself is
// the measured response and the refused destination receives zero traffic.
const MAX_REDIRECTS = 0; // same hop policy as probe.ts::MAX_REDIRECTS
const ALLOW_PRIVATE = true;
const TARGET_HOST = "127.0.0.1";

function redirectOrigin(u) {
  const m = /^([a-zA-Z][a-zA-Z0-9+.\-]*:\/\/)([^\/?#]*)/.exec(u);
  return m ? m[1] + m[2] : null;
}

function redirectDirPath(u) {
  const m = /^[a-zA-Z][a-zA-Z0-9+.\-]*:\/\/[^\/?#]*(\/[^?#]*)?/.exec(u);
  const path = m && m[1] ? m[1] : "/";
  return path.slice(0, path.lastIndexOf("/") + 1);
}

function resolveRedirectUrl(currentUrl, location) {
  const loc = String(location).trim();
  if (loc === "") return null;
  if (/^[a-zA-Z][a-zA-Z0-9+.\-]*:/.test(loc)) return loc; // absolute; scheme re-checked below
  if (loc.slice(0, 2) === "//") {
    const m = /^([a-zA-Z][a-zA-Z0-9+.\-]*:)/.exec(currentUrl);
    return m ? m[1] + loc : null;
  }
  const origin = redirectOrigin(currentUrl);
  if (origin === null) return null;
  if (loc.charAt(0) === "/") return origin + loc;
  return origin + redirectDirPath(currentUrl) + loc;
}

function parseRedirectAuthority(url) {
  const m = /^[a-zA-Z][a-zA-Z0-9+.\-]*:\/\/([^\/?#]*)/.exec(url);
  if (!m) return { ok: false, check: "redirect_blocked_unparseable" };
  const authority = m[1];
  if (authority.indexOf("@") !== -1) return { ok: false, check: "redirect_blocked_credentials" };
  let host = authority;
  if (host.charAt(0) === "[") {
    const end = host.indexOf("]");
    if (end === -1) return { ok: false, check: "redirect_blocked_unparseable" };
    host = host.slice(1, end);
  } else {
    const colon = host.lastIndexOf(":");
    if (colon !== -1) host = host.slice(0, colon);
  }
  host = host.toLowerCase().replace(/\.$/, "");
  if (host === "") return { ok: false, check: "redirect_blocked_unparseable" };
  return { ok: true, host: host };
}

function isIpLiteralHost(h) {
  return /^\d{1,3}(\.\d{1,3}){3}$/.test(h) || h.indexOf(":") !== -1;
}

// Same policy classes as app/services/target_url_safety.py, evaluated
// statically (k6 has no DNS resolution API): cloud-metadata/link-local
// unconditionally, private ranges only when TARGET_SSRF_POLICY permits.
function redirectHostBlockReason(host) {
  const h = host;
  if (h === "169.254.169.254" || h === "100.100.100.200" || h === "metadata.google.internal") {
    return "redirect_blocked_metadata_host";
  }
  const v4 = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(h);
  if (v4) {
    const a = Number(v4[1]);
    const b = Number(v4[2]);
    const c = Number(v4[3]);
    const d = Number(v4[4]);
    if (a > 255 || b > 255 || c > 255 || d > 255) return "redirect_blocked_unparseable";
    if (a === 169 && b === 254) return "redirect_blocked_metadata_host"; // 169.254.0.0/16
    if (a === 100 && b === 100 && c === 100 && d === 200) return "redirect_blocked_metadata_host";
    if (!ALLOW_PRIVATE) {
      if (a === 127 || a === 10 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168)) {
        return "redirect_blocked_private_host";
      }
    }
    return null;
  }
  if (h.indexOf(":") !== -1) {
    // Do not approximate IPv6 normalization with prefix regexes: mapped
    // and expanded spellings can disguise private/metadata destinations.
    // Local MVP permits only canonical loopback here; other IPv6 redirect
    // destinations are unavailable until validated by a proper IP parser.
    if (h !== "::1") return "redirect_blocked_unvalidated_ipv6";
    if (/^fe[89ab]/.test(h)) return "redirect_blocked_metadata_host"; // fe80::/10
    if (!ALLOW_PRIVATE && (/^f[cd]/.test(h) || h === "::1" || h === "::")) {
      return "redirect_blocked_private_host";
    }
    return null;
  }
  if (!ALLOW_PRIVATE && (h === "localhost" || /\.localhost$/.test(h))) {
    return "redirect_blocked_private_host";
  }
  return null;
}

function checkRedirectDestination(currentUrl, location) {
  const next = resolveRedirectUrl(currentUrl, location);
  if (next === null) return { ok: false, check: "redirect_blocked_unparseable" };
  const schemeMatch = /^([a-zA-Z][a-zA-Z0-9+.\-]*):/.exec(next);
  const scheme = schemeMatch ? schemeMatch[1].toLowerCase() : "";
  if (scheme !== "http" && scheme !== "https") {
    return { ok: false, check: "redirect_blocked_scheme" };
  }
  const parsed = parseRedirectAuthority(next);
  if (!parsed.ok) return parsed;
  const reason = redirectHostBlockReason(parsed.host);
  if (reason !== null) return { ok: false, check: reason };
  if (parsed.host === TARGET_HOST) return { ok: true, url: next }; // authorized target host
  if (isIpLiteralHost(parsed.host)) return { ok: true, url: next }; // statically validated above
  return { ok: false, check: "redirect_blocked_unvalidated_host" };
}

function requestWithRedirectPolicy(method, url, body, params) {
  let currentUrl = url;
  let currentMethod = method;
  let currentBody = body;
  let hop = 0;
  while (true) {
    const p = Object.assign({}, params, { redirects: 0 }); // k6 never auto-follows
    let res;
    if (currentMethod === "get" || currentMethod === "head") {
      res = http[currentMethod](currentUrl, p);
    } else {
      res = http[currentMethod](currentUrl, currentBody, p);
    }
    if (res.status < 300 || res.status >= 400) return res;
    const location = res.headers["Location"] || res.headers["location"];
    if (!location) {
      check(res, { redirect_not_followed_no_location: () => true });
      return res;
    }
    if (hop >= MAX_REDIRECTS) {
      check(res, { redirect_not_followed_hop_limit: () => true });
      return res;
    }
    const verdict = checkRedirectDestination(currentUrl, location);
    if (!verdict.ok) {
      check(res, { [verdict.check]: () => true });
      return res;
    }
    // Credentials are scoped to the approved origin (including port and
    // scheme). A policy-valid IP is not permission to forward credentials.
    if (Object.keys(AUTH_HEADERS).length > 0 &&
        redirectOrigin(currentUrl) !== redirectOrigin(verdict.url)) {
      check(res, { redirect_blocked_auth_origin: () => true });
      return res;
    }
    // This hop is about to be followed: record its status exactly once here;
    // the chain's FINAL response is recorded by the caller (recordHttpStatus
    // after the wrapper returns), so every observed status counts once.
    recordHttpStatus(res);
    if (res.status === 303 || ((res.status === 301 || res.status === 302) && currentMethod !== "get")) {
      currentMethod = "get";
      currentBody = null;
    }
    currentUrl = verdict.url;
    hop += 1;
  }
}

export default function () {
  // Special-cased dependency: /checkout requires a real cart_id from a
  // prior /cart call -- see script_renderer.py module docstring. The
  // /cart call below is intentionally untagged: it is an internal
  // dependency of the /checkout experiment, not itself a selected
  // endpoint, so it is not reported as separate per-endpoint evidence.
  const cartRes = requestWithRedirectPolicy("post",
    BASE_URL + "/cart",
    JSON.stringify({"product_id": 1, "quantity": 1}),
    { headers: Object.assign({}, AUTH_HEADERS, { 'Content-Type': 'application/json' }) }
  );
  recordHttpStatus(cartRes);
  let cartId = null;
  try { cartId = JSON.parse(cartRes.body).cart_id; } catch (e) { cartId = null; }
  const checkoutBody = Object.assign({}, {"cart_id": "test"}, { cart_id: cartId });
  const res_checkout = requestWithRedirectPolicy("post",
    BASE_URL + "/checkout",
    JSON.stringify(checkoutBody),
    { headers: Object.assign({}, AUTH_HEADERS, { 'Content-Type': 'application/json' }), tags: { endpoint: "endpoint_0" } }
  );
  recordHttpStatus(res_checkout);
  check(res_checkout, { 'checkout: got a response': (r) => r.status !== 0 });

  sleep(0.2);
}
