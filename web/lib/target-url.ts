export type TargetUrl = { ok: true; url: string } | { ok: false; message: string };

const NOT_A_URL = "Enter a web address, like https://example.com.";
const NOT_PUBLIC = "Enter the address of a public page on the web.";

/**
 * Parses what the user typed into the address of a public http(s) page.
 * A missing scheme means https. Shared by the URL field and POST /api/jobs.
 */
export function parseTargetUrl(input: string): TargetUrl {
  const trimmed = input.trim();
  if (!trimmed) return { ok: false, message: NOT_A_URL };
  const hasScheme = /^[a-z][a-z\d+.-]*:/i.test(trimmed);
  let url: URL;
  try {
    url = new URL(hasScheme ? trimmed : `https://${trimmed}`);
  } catch {
    return { ok: false, message: NOT_A_URL };
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return { ok: false, message: NOT_A_URL };
  if (url.username || url.password) return { ok: false, message: NOT_A_URL };
  if (!isPublicHost(url.hostname)) return { ok: false, message: NOT_PUBLIC };
  return { ok: true, url: url.href };
}

function isPublicHost(hostname: string): boolean {
  const host = hostname.toLowerCase().replace(/\.$/, "");
  if (host.startsWith("[")) return isPublicIPv6(host.slice(1, -1));
  const ipv4 = parseIPv4(host);
  if (ipv4) return isPublicIPv4(ipv4);
  if (!host.includes(".")) return false;
  return !/(^|\.)(localhost|local|internal|localdomain|home\.arpa)$/.test(host);
}

function parseIPv4(host: string): number[] | null {
  const parts = host.split(".");
  if (parts.length !== 4 || !parts.every((p) => /^\d{1,3}$/.test(p))) return null;
  const octets = parts.map(Number);
  return octets.every((o) => o <= 255) ? octets : null;
}

function isPublicIPv4([a, b]: number[]): boolean {
  return !(
    a === 0 ||
    a === 10 ||
    a === 127 ||
    (a === 100 && b >= 64 && b <= 127) ||
    (a === 169 && b === 254) ||
    (a === 172 && b >= 16 && b <= 31) ||
    (a === 192 && b === 168) ||
    (a === 198 && (b === 18 || b === 19)) ||
    a >= 224
  );
}

function isPublicIPv6(host: string): boolean {
  if (host === "::" || host === "::1") return false;
  const mapped = host.match(/^::ffff:(.+)$/);
  if (mapped) {
    const ipv4 = parseIPv4(mapped[1]) ?? hexToIPv4(mapped[1]);
    return ipv4 ? isPublicIPv4(ipv4) : false;
  }
  const first = parseInt(host.split(":")[0] || "0", 16);
  const isUniqueLocal = (first & 0xfe00) === 0xfc00;
  const isLinkLocal = (first & 0xffc0) === 0xfe80;
  const isMulticast = (first & 0xff00) === 0xff00;
  return !(isUniqueLocal || isLinkLocal || isMulticast);
}

/** WHATWG URL serializes `::ffff:127.0.0.1` as `::ffff:7f00:1`. */
function hexToIPv4(tail: string): number[] | null {
  const groups = tail.split(":");
  if (groups.length !== 2) return null;
  const [hi, lo] = groups.map((g) => parseInt(g, 16));
  return [hi >> 8, hi & 255, lo >> 8, lo & 255];
}
